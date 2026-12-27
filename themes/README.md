# Photo themes

The photo themes that Elemental offers under Settings → Theme → Get more, besides the ones that come with it.
Add-ons look at `list.json` once a day, so a theme added here shows up without an update of the add-on (in versions after 2.3.2).

- `list.json`: the themes, the newest first: name, photographer, colors, and the size and SHA-256 of the pictures
- `small/`: a small picture of each, for its card
- The photos themselves are in the [`themes` release](https://github.com/ger1atric/elemental/releases/tag/themes)

## Add one

You need Python with Pillow, and the [GitHub CLI](https://cli.github.com) to upload the photo.

```bash
python3 themes/add_theme.py photo.jpg --name "Lake Bled" --by "Johnny Africa" --page https://unsplash.com/photos/O6oV0dCO67Y --upload
```

Then commit and push the `themes` folder. Upload the photo before you push, or the theme shows up without a photo to download.

The colors are copied from the built-in theme whose photo looks the most like it. Use `--like na_pali` to pick another one,
`--colors colors.json` for your own (`{"light": {…}, "dark": {…}}`, the same fields as in `addon/themes.py`), or `--photo-only`
for a photo without colors. Running it again for the same name replaces the theme and gives the photo a new number.

`--remove "Lake Bled"` takes one off the list. Keep its photo in the release: people who use it on another device still need it.

Only photos with the [Unsplash License](https://unsplash.com/license), not Unsplash+.
