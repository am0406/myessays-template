#!/usr/bin/env bash
# Render the site, password-protect every HTML page with StatiCrypt, and
# publish the encrypted _site/ to Netlify.
#
# First publish: Quarto creates a new Netlify site, which Netlify gives a
# random name (<random>.netlify.app). If you rename it (Netlify: Site
# configuration > Change site name), keep it neutral: no name, no topics.
# Quarto then records the site in _publish.yml and reuses it.
#
# Password: set STATICRYPT_PASSWORD in the environment, or put a line
#   STATICRYPT_PASSWORD=your-password
# in a .env file next to this script (.env is gitignored).
#
# Optional: STATICRYPT_REMEMBER_DAYS (default 30) controls how long the
# "Remember me" checkbox keeps a reader logged in.
#
# ./publish.sh --dry-run does everything (render, embed, encrypt, checks)
# except upload, so the encrypted _site/ can be inspected first.
set -euo pipefail
cd "$(dirname "$0")"

STATICRYPT_VERSION="3.5.4"
REMEMBER_DAYS="${STATICRYPT_REMEMBER_DAYS:-30}"
ROBOTS_META='<meta name="robots" content="noindex, nofollow">'

die() { echo "publish.sh: $*" >&2; exit 1; }

DRY_RUN=0
case "${1:-}" in
  "") ;;
  --dry-run) DRY_RUN=1 ;;
  *) die "unknown argument: $1 (only --dry-run is accepted)" ;;
esac

# --- password ---------------------------------------------------------------
# The environment wins; otherwise read .env literally (it is not sourced, so
# characters like $ or ` in the password are safe).
if [[ -z "${STATICRYPT_PASSWORD:-}" && -f .env ]]; then
  line="$(grep -E '^[[:space:]]*(export[[:space:]]+)?STATICRYPT_PASSWORD=' .env | tail -n 1 || true)"
  value="${line#*STATICRYPT_PASSWORD=}"
  value="${value%$'\r'}"
  if [[ "$value" =~ ^\"(.*)\"$ || "$value" =~ ^\'(.*)\'$ ]]; then
    value="${BASH_REMATCH[1]}"
  fi
  STATICRYPT_PASSWORD="$value"
fi
[[ -n "${STATICRYPT_PASSWORD:-}" ]] ||
  die "no password: set STATICRYPT_PASSWORD or add it to .env (see the top of this script)"
# StatiCrypt reads the password from this variable, so it never appears on a
# command line or in the process list.
export STATICRYPT_PASSWORD

# --- render -----------------------------------------------------------------
quarto render

# --- close leaks StatiCrypt can't cover ---------------------------------------
# These are disabled in _quarto.yml / index.qmd; refuse to publish if one
# reappears (e.g. after a config change).
for f in search.json sitemap.xml index.xml robots.txt; do
  [[ ! -e "_site/$f" ]] || die "_site/$f exists; it would expose the site unencrypted"
done
# listings.json lists every post URL in plain text and nothing loads it at runtime.
rm -f _site/listings.json
# Nothing from the raw imports folder may be published.
if find _site -iname '*.docx' -o -iname '*.pptx' -o -path '*inbox*' | grep -q .; then
  die "_site contains files from inbox/ or raw .docx/.pptx files"
fi
# StatiCrypt only encrypts .html, so move every image and PDF into the pages
# that use them (and delete the originals) before encrypting.
python3 inline-assets.py _site

# --- encrypt ----------------------------------------------------------------
# Encrypts every .html file under _site/ in place; other files are left as is.
# The password page gets a generic title and nothing else from the site.
npx --yes "staticrypt@${STATICRYPT_VERSION}" _site/* -r -d _site --remember "$REMEMBER_DAYS" \
  --template-title "Private"

# The encrypted wrapper page is what crawlers see, and StatiCrypt's template
# has no robots tag, so add one to every page.
find _site -name '*.html' -print0 | while IFS= read -r -d '' f; do
  grep -q 'name="robots"' "$f" ||
    ROBOTS_META="$ROBOTS_META" perl -0pi -e 's/<head>/<head>\n$ENV{ROBOTS_META}/i' "$f"
done

# Refuse to publish if any page is still plain HTML.
unencrypted="$(find _site -name '*.html' -exec grep -L 'staticryptConfig' {} +)"
[[ -z "$unencrypted" ]] || die "these pages are not encrypted, not publishing:
$unencrypted"
missing_robots="$(find _site -name '*.html' -exec grep -L 'name="robots"' {} +)"
[[ -z "$missing_robots" ]] || die "these pages lack a robots tag, not publishing:
$missing_robots"
# Everything else would be served unencrypted: only Quarto's generic theme
# files (site_libs/, styles.css) may sit next to the encrypted pages.
plain="$(find _site -type f ! -name '*.html' ! -path '_site/site_libs/*' ! -path '_site/styles.css')"
[[ -z "$plain" ]] || die "these files would be published unencrypted, not publishing:
$plain"
# No original folder/file name, post title, description, category, site
# title or author name may be readable outside the encryption.
python3 leak-check.py _site

if (( DRY_RUN )); then
  echo "publish.sh: dry run finished; encrypted site is in _site/ (nothing was published)"
  exit 0
fi

# --- publish ----------------------------------------------------------------
if [[ ! -f _publish.yml ]]; then
  echo "publish.sh: first publish: Netlify will create a new site with a random name."
  echo "publish.sh: if you rename it later, choose something neutral (no name, no topics)."
fi
# --no-render: publish the encrypted files as they are.
quarto publish netlify --no-render
