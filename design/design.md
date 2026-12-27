# Khidmeti (خدمتي) Design Guide

## Principles
Modern, professional, simple, rooted in Mauritanian identity. Mobile first, short paths, plain words, every icon has a label.

## Colors
| Token | Hex | Use |
|---|---|---|
| green | #0B5D3B | header, links, icons |
| green-dark | #08452C | hover, pressed |
| gold | #F4C542 | main button (dark text), logo on green |
| red | #B8322C | top stripe, errors, urgent |
| indigo | #23305C | secondary accent (melahfa dye) |
| sand | #EFE6D3 | soft panels |
| background | #FBFAF7 | page |
| surface | #FFFFFF | cards, inputs |
| ink | #1C2333 | text |
| muted | #4A5066 | secondary text |
| line | #E3D9C2 | card borders |
| input-line | #8C826B | input borders |

## Typography
- Headings: Alexandria 600/800. Body: IBM Plex Sans Arabic 400/600 (Arabic and French).
- Sizes: logo 26, h1 22, h2 18, body 16, small 14. Arabic line-height 1.6 to 1.8.

## Shape and spacing
- Spacing steps: 4, 8, 12, 16, 20, 24.
- Profession tiles: radius 16px top, 4px bottom. Buttons and inputs: radius 12px. No heavy shadows.
- Touch targets at least 44px; main button 56px.

## Home page, top to bottom
1. Green header with 6px red top stripe: logo خدمتي, language button (Français), question "أي خدمة تحتاج اليوم؟", user's city.
2. "اختر المهنة": 3-column grid of 9 professions (line icon + label), then "عرض كل المهن".
3. Search field.
4. Gold button "انشر طلبك".
5. Sand panel "كيف تعمل خدمتي؟".
6. Top providers (below the fold).
7. Bottom bar: الرئيسية، طلباتي، الرسائل، حسابي.

## Larger screens
Max width 1140px; grid 4 columns on tablet, 6 on desktop; bottom bar becomes a top navbar.

## Rules
RTL by default (Arabic), LTR for French; use Bootstrap 5 RTL and logical CSS properties. Text contrast at least 4.5:1. Stroke SVG icons, no emoji. Visible keyboard focus. Compressed, lazy-loaded images.
