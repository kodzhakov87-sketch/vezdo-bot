# Font and brand provenance

Body: Manrope variable, local Latin, Latin extended and Cyrillic WOFF2 subsets.
Heading: Onest variable, converted losslessly to WOFF2 from the official source:
https://github.com/google/fonts/blob/main/ofl/onest/Onest%5Bwght%5D.ttf

Both families use SIL Open Font License 1.1. Licenses are bundled in assets.
Onest: https://github.com/google/fonts/blob/main/ofl/onest/OFL.txt
Manrope: https://github.com/google/fonts/blob/main/ofl/manrope/OFL.txt

`fontTools.ttLib` confirms Manrope wght 200–800 and Onest wght 100–900.
Those ranges are declared as variable ranges, with UI using 400/500/600.
The union of Manrope subsets and the single Onest file contains
`č ć š ž đ ś ź` and Russian characters. No external font requests at runtime.

`scripts/build_brand_assets.py` builds the outlined SVG logo/favicon and PNG
apple/OG images from those same bundled font sources. Install the dev extra
for fonttools[woff]; there is no new server runtime dependency. The M keeps
its gold frame, while glyph paths remove dependency on locally installed fonts.
Run twice to verify reproducibility before changing assets.
