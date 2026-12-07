# Pip

Pip is the one character on the website, in Pip Desk and in the Android and iPhone apps. There is no choice of look.

## One design language

The website, Pip Desk, the Android app and the iPhone app are one product and must look like one. When one of them is redesigned, the others follow in the same change or the next one.

- **Palette.** Pine, pear, paper, ink, muted, line, card and on-pine, each with a dark value. Android's `colors.xml` is the source. `apps/desktop/tests/design.spec.ts` fails if the Desk, the iPhone palette or `website/dist/style.css` differ from it.
- **Type.** DM Serif for display words, such as Pip's name and headlines. DM Sans for everything else.
- **Shapes.** Rounded cards on paper, pill buttons, and chat bubbles. Your messages use the accent (pine in light mode, pear in dark mode); Pip's use the card colour.
- **Tone.** Minimal and quiet, with plenty of space and one main action per screen. The website follows Kami's calm layout: saved things drift around Pip, with one button.

## The character

Pip is a flat lime seed with two leaves, two dark eyes and a small smile. Its body is `#a9d470`, its leaves `#2f6b42` and `#63a84d`, and its eyes and mouth `#15241e`. It is the website's vector shapes in a 200 × 200 box, drawn natively at any size:

- **Website**: inline SVG in `website/dist/index.html`. The browser tab uses `website/dist/assets/pip-icon.svg`.
- **Pip Desk**: inline SVG (`apps/desktop/src/Pip.tsx`) beside the name, on Home's greeting card and in the circle overlay.
- **Android**: a VectorDrawable (`mobile/android/app/src/main/res/drawable/pip_look_pip.xml`) in the chat header and the welcome portrait.
- **iPhone**: SwiftUI paths (`mobile/ios/Shared/PipPortrait.swift`) in the chat header, the welcome portrait, the Settings header and the Live Activity.

## App icons

[`pip.svg`](pip.svg) is Pip framed square for app icons.

- **Pip Desk**: `pip.svg` rendered at 1024 px on a transparent background, then `npx tauri icon` in `apps/desktop`. Only the five files that `tauri.conf.json` lists are kept in `src-tauri/icons`.
- **Android**: an adaptive icon (`res/mipmap-anydpi-v26/pip_launcher.xml`) with the Pip drawable on pear, inside the 66 dp safe circle.
- **iPhone**: Pip on pear, as an opaque 1024 px PNG (`mobile/ios/App/Assets.xcassets/AppIcon.appiconset/Pip.png`).

## Earlier concepts

### Sprout (retired)

Sprout, a rendered lime-green seedling with a broad face, large dark eyes and two leaves, was the earlier desktop pet. It had nine expressions: idle, happy, dizzy, typing, focused, listening, thinking, speaking and surprised. Pip replaced it in Pip Desk and the phone apps. The legacy Python companion and the Mac preview still show it. See [the three character studies and generation prompts](avatar-options/README.md).

![Sprout's full-body poses](../art/desk.png)

### Latch, Mote and Spool

![Latch, Mote and Spool with happy and dizzy expressions](avatar-options.png)

From left to right: **Latch**, an apricot crab carrying a binder clip; **Mote**, a cream-and-indigo moth with a mint screen; **Spool**, a coral cassette with reel eyes. These are full-body choices for Windows. The small K150 uses two eyes, a blink, and animated spiral eyes on shake. The enclosure decision comes after the bench test.

Generated as one selection sheet with the built-in image generator.

**Art prompt**

Create ONE wide landscape character selection sheet for Pip, a small desktop and wearable robot. Bone-white paper background, three equally spaced columns with no frame, heading, lettering, numbers or logos. One original collectible character per column, same size, facing forward in a slight three-quarter view. Left: Latch, a shy apricot hermit crab carrying a miniature navy binder-clip shell, two tiny claws, eyes in the shell display. Center: Mote, a round cream and ink-blue lunar moth, folded scalloped wings hugging a tiny mint rectangular face screen, expressive antennae, two dark sleepy eyes. Right: Spool, a bright coral cassette-tape robot, twin spool windows doubling as curious eyes, ochre roller feet and a simple hinged handle. High quality art-directed pixel art with a restrained palette, crisp stepped silhouettes, minimal cel shading, charm readable at tiny sizes. Each column has one large idle full body and directly underneath a much smaller pair of head sprites: happy blink and dizzy spiral eyes. No other objects, no subtitles. Maintain substantial white space between characters. This is one illustration for making a design selection.
