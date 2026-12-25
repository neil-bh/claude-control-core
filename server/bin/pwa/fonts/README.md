# Web terminal fonts

Subset WOFF2 files the board serves so its terminal (and the history and conversation views) can draw every
mark Claude Code uses on any device. Rebuild with `tools/build-fonts`.

| File | Source | Licence |
|---|---|---|
| board-mono.woff2, board-mono-bold.woff2, board-mono-italic.woff2 | DejaVu Sans Mono 2.37 (Book, Bold, Oblique) | Bitstream Vera Fonts licence, with DejaVu changes in the public domain |
| board-punct.woff2 | DejaVu Sans 2.37 | as above |
| board-sym2.woff2 | Noto Sans Symbols 2 | SIL Open Font License 1.1 |
| board-sym1.woff2 | Noto Sans Symbols | SIL Open Font License 1.1 |
| board-math.woff2 | Noto Sans Math | SIL Open Font License 1.1 |

The files are subsets (character ranges only, outlines unchanged). The full licence texts ship with the
originals: `/usr/share/doc/fonts-dejavu-core/copyright` for DejaVu, and https://openfontlicense.org for Noto.
