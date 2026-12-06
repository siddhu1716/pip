# Pip's look

## One design language

The website, Pip Desk, the Android app and the iPhone app are one product and must look like one. When one of them is redesigned, the others follow in the same change or the next one.

- **Palette.** Pine, pear, paper, ink, muted, line, card and on-pine, each with a dark value. Android's `colors.xml` is the source. `apps/desktop/tests/design.spec.ts` fails if the Desk, the iPhone palette or `website/dist/style.css` differ from it.
- **Type.** DM Serif for display words, such as Pip's name and headlines. DM Sans for everything else.
- **Shapes.** Rounded cards on paper, pill buttons, and chat bubbles. Your messages use the accent (pine in light mode, pear in dark mode); Pip's use the card colour.
- **Tone.** Minimal and quiet, with plenty of space and one main action per screen. The website follows Kami's calm layout: saved things drift around Pip, with one button.

## Choosing a look

People choose how Pip looks. The website offers three looks today; the apps come next.

- **Pip** (default): a flat lime seed with two leaves and two dark eyes. It is drawn as vector shapes in a 200 × 200 box (see `website/dist/index.html`), so every platform can draw it natively at any size, blink, and look toward the pointer.
- **Sprout**: the rendered character below, with nine expressions.
- **Robot**: Pip's eyes on a small screen, the face of the planned desk dock. Pear eyes on a pine screen with a leaf antenna.

## Sprout

Sprout is a lime-green seedling with a broad face, large dark eyes and two leaves. Its silhouette and eyes stay readable at the desktop pet’s small size. Click Sprout to write or speak, drag to move, and shake for spiral eyes.

![Sprout's full-body poses](../art/desk.png)

The desktop pet and desk view share nine expressions: idle, happy, dizzy, typing, focused, listening, thinking, speaking and surprised. The phone apps use the idle portrait. See [the three character studies and generation prompts](avatar-options/README.md).

## Earlier concepts

![Latch, Mote and Spool with happy and dizzy expressions](avatar-options.png)

From left to right: **Latch**, an apricot crab carrying a binder clip; **Mote**, a cream-and-indigo moth with a mint screen; **Spool**, a coral cassette with reel eyes. These are full-body choices for Windows. The small K150 uses two eyes, a blink, and animated spiral eyes on shake. The enclosure decision comes after the bench test.

Generated as one selection sheet with the built-in image generator.

**Art prompt**

Create ONE wide landscape character selection sheet for Pip, a small desktop and wearable robot. Bone-white paper background, three equally spaced columns with no frame, heading, lettering, numbers or logos. One original collectible character per column, same size, facing forward in a slight three-quarter view. Left: Latch, a shy apricot hermit crab carrying a miniature navy binder-clip shell, two tiny claws, eyes in the shell display. Center: Mote, a round cream and ink-blue lunar moth, folded scalloped wings hugging a tiny mint rectangular face screen, expressive antennae, two dark sleepy eyes. Right: Spool, a bright coral cassette-tape robot, twin spool windows doubling as curious eyes, ochre roller feet and a simple hinged handle. High quality art-directed pixel art with a restrained palette, crisp stepped silhouettes, minimal cel shading, charm readable at tiny sizes. Each column has one large idle full body and directly underneath a much smaller pair of head sprites: happy blink and dizzy spiral eyes. No other objects, no subtitles. Maintain substantial white space between characters. This is one illustration for making a design selection.
