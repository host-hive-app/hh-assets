# HostHive brand assets

Every HostHive logo, icon and brand file, built from one script: `source/build_brand.py`. The mark is drawn
from geometry (the hexagon, faces, roof, window and calendar rings), so every file is exact at any size.
Regenerate rather than edit a PNG by hand:

```
python3 source/build_brand.py     # needs Pillow, shapely, fontTools, the Inter font (OFL) and vectorcraft-cli
```

`brand/hosthive-brand-sheet.png` shows everything on one page.

## What's here

| Folder | Files |
|---|---|
| `logo/svg/` | The masters: `hosthive-mark-*`, `hosthive-logo-horizontal-*`, `hosthive-logo-stacked-*`, each in `color`, `on-dark` (for navy or dark backgrounds), `navy` (one color) and `white` (reversed) |
| `logo/source/` | **Editable sources** of every master: `.ai` (opens in Illustrator, layers and paths intact), `.eps` (RGB, for print shops and older tools), `.pdf` (vector) and `.vectorcraft` (VectorCraft native) |
| `logo/png/` | The same as transparent PNGs: the mark at 256 to 2048 px, the horizontal logo 128/256/512 px tall, the stacked logo 1024 px tall |
| `web/` | `favicon.ico` (16/32/48), `favicon.svg`, `favicon-16/32/48`, `apple-touch-icon.png` (180, white: iOS draws transparency black), `android-chrome-192/512`, `maskable-192/512` |
| `app-icons/` | iOS app icon (1024, white), Android adaptive foreground, background and monochrome (1024) |
| `email/` | `hosthive-email-logo-420.png` (shown at 140 px, so 3x), `hosthive-email-header-120h.png` (horizontal logo) |
| `social/` | `profile-avatar-1024.png` (safe inside a circle crop), `share-card-1200x630.png` |
| `brand/` | `colors.json`, `hosthive-brand-sheet.png` |
| `source/` | `build_brand.py`, which writes all of the above (the geometry is the true master; edit there, or in a `logo/source/` file for one-off work) |

## Colors

| Name | Hex | Used for |
|---|---|---|
| Navy | `#00446D` | Top, walls, roof, rings, wordmark |
| Blue | `#3B9DFF` | Left face, window |
| Sky | `#6FB5EF` | Right face |
| White | `#FFFFFF` | Backgrounds, the house |

Wordmark: Inter SemiBold, outlined in the SVGs, so it needs no font to display.

## Files other apps load by URL

Emails, PDF reports and the apps load these by name, so they stay at the repo root and the script rewrites
them in place: `hosthive_email_logo.png`, `apple-touch-icon.png`, `android-chrome-192x192.png`,
`android-chrome-512x512.png`, `favicon.ico`, `favicon-16x16.png`, `mobile_icon.png`, `mobile_adaptive-icon.png`.
Keep their names. `facebook.png`, `twitter.png`, `instagram.png`, `linkedin.png` (email footer links),
`password_reset.png` and `propertyCheck/` are not brand files and are left as they were.

## Hosting

Served at **https://assets.hosthive.io/** by nginx (`Dockerfile`, `deploy/nginx.conf`) as a Coolify app on the
`hosthive` server (CT 142), behind the homelab-public tunnel; a push to `main` redeploys it. Set up and
checked by `homelab/hosthive/18-create-assets-app.sh`. Emails, PDF reports and the apps load files from there,
so a file's name is its address: rename nothing at the root or in `propertyCheck/`.
