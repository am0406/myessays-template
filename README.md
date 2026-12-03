# Private Quarto essay site (template)

A [Quarto](https://quarto.org) blog that is rendered locally, password-protected
page by page with [StatiCrypt](https://github.com/robinmoisson/staticrypt),
checked for leaks, and published to [Netlify](https://www.netlify.com).
Readers get a generic "Private" password page; nothing about the site (titles,
topics, author, file names) is readable without the password.

## Requirements

- Quarto (1.6 or later)
- Node.js, for `npx` (StatiCrypt is downloaded on first run, pinned to 3.5.4)
- Python 3 (standard library only)
- macOS `sips` (optional): used to shrink listing thumbnails
- A Netlify account (`quarto publish` prompts you to log in the first time)

## Files

| File | What it does |
|------|--------------|
| `_quarto.yml` | Site config. Turns off search, sitemap and robots discovery (no `site-url`, `search: false`), adds a `noindex, nofollow` meta tag, and never renders `inbox/`. |
| `index.qmd` | Front page: a "Start here" list (posts with `featured: true`) and an "All posts" list. |
| `about.qmd` | About page. Add `image: profile.jpg` to the header if you want a photo. |
| `styles.css` | Your CSS overrides (empty to start). |
| `posts/_metadata.yml` | Defaults for every post (author, banner title block, frozen output). |
| `posts/<id>/index.qmd` | One folder per post. `posts/x7k2qp/` is the one example post; copy its front matter for new posts. |
| `post-ids.tsv` | Maps each random post id to its original folder and file names, so the leak check can look for them. |
| `publish.sh` | Render, embed assets, encrypt, check, publish (details below). |
| `inline-assets.py` | Moves images and PDFs into the HTML pages that use them, because StatiCrypt only encrypts `.html`. |
| `leak-check.py` | Fails if any title, subtitle, description, category, author, site title or original file name is readable outside the encryption, or if any page `<title>` is not `Private`. |

## Setup

1. Set the site title in `_quarto.yml` and `index.qmd`, the author in
   `posts/_metadata.yml`, and the links in `_quarto.yml` and `about.qmd`.
2. Pick a password and put it in `.env` next to `publish.sh` (gitignored):

   ```
   STATICRYPT_PASSWORD=your-password
   ```

   Or export `STATICRYPT_PASSWORD` in your shell. `.env` is read literally,
   not sourced, so characters like `$` in the password are fine.
3. Optional: `STATICRYPT_REMEMBER_DAYS` (default 30) sets how long "Remember
   me" keeps a reader logged in.

## Adding a post

1. Make a folder with a short random name, for example
   `python3 -c "import secrets,string; print(''.join(secrets.choice(string.ascii_lowercase+string.digits) for _ in range(6)))"`.
2. Write `posts/<id>/index.qmd` (copy the front matter from `posts/x7k2qp/`).
   Put images and PDFs next to it and link them relatively.
3. Add a line to `post-ids.tsv`: `<id>`, a tab, the original folder name, a tab,
   then the original file names separated by commas.
4. Keep raw originals (Word files etc.) in `inbox/`, which is gitignored and
   never rendered.

## Publishing

```
./publish.sh --dry-run   # everything except the upload; inspect _site/
./publish.sh             # the same, then publish to Netlify
```

`publish.sh` runs, in order:

1. `quarto render`
2. Refuses to go on if `search.json`, `sitemap.xml`, `index.xml` or
   `robots.txt` exists, deletes `listings.json`, and refuses if any `.docx`,
   `.pptx` or `inbox/` file reached `_site/`.
3. `inline-assets.py _site`: embeds images and PDFs in their pages.
4. StatiCrypt encrypts every `.html` file in place, with the page title "Private".
5. Adds the robots `noindex` tag to every encrypted page.
6. Refuses to publish if any page is unencrypted, lacks the robots tag, or any
   file other than Quarto's theme files (`site_libs/`, `styles.css`) would be
   served in plain form.
7. `leak-check.py _site`
8. `quarto publish netlify --no-render`

On the first publish Netlify creates a site with a random
`<random>.netlify.app` name. If you rename it, keep the name neutral. Quarto
saves the site ID in `_publish.yml`, which is gitignored here so it does not
end up in your repo.

## What is kept out of git

`.env` (password), `.staticrypt.json` (StatiCrypt's salt, created on the first
run; keep it so "Remember me" logins survive later publishes), `_publish.yml`
(Netlify site ID), `_site/`, `.quarto/` and `inbox/`.

## Limits

StatiCrypt is client-side encryption: anyone with the password can read and
share everything, and the encrypted pages can be downloaded and attacked
offline, so use a long password. Quarto's theme files in `site_libs/` are
public, but they are the same for every Quarto site.
