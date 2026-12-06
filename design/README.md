# Pip's look

## Choosing a look

People choose how Pip looks on each device. Pip Desk, the Android app and the iPhone app each offer the website's three looks under **Choose your Pip** in Settings. The choice is a local preference on that device. Pip is the default.

- **Pip** (default): a flat lime seed with two leaves and two dark eyes. It is the website's vector shapes in a 200 × 200 box, drawn natively at any size: inline SVG in the Desk (`apps/desktop/src/Look.tsx`), a VectorDrawable on Android (`res/drawable/pip_look_pip.xml`) and SwiftUI paths on the iPhone (`mobile/ios/App/PipLook.swift`).
- **Sprout**: the rendered character below, with nine expressions.
- **Robot**: Pip's eyes on a small screen, the face of the planned desk dock. Pear eyes with a soft glow on a pine screen, with a leaf antenna (`res/drawable/pip_look_robot.xml` on Android).

The seed's body is `#a9d470`, its leaves `#2f6b42` and `#63a84d`, and its eyes and mouth `#15241e`. The robot's head is pine (`#24493f` in dark mode), its screen `#0b1d18` (`#0a1814`), and its neck and base the palette's line colour.

The Desk shows the chosen look beside its name, on Home's greeting card and in the circle overlay. The phones show it in the chat header and the welcome portrait, and the iPhone also in the Settings header. App icons and the iPhone's Live Activity keep Sprout.

## Sprout

Sprout is a lime-green seedling with a broad face, large dark eyes and two leaves. Its silhouette and eyes stay readable at the desktop pet’s small size. Click Sprout to write or speak, drag to move, and shake for spiral eyes.

![Sprout's full-body poses](../art/desk.png)

The desktop pet and desk view share nine expressions: idle, happy, dizzy, typing, focused, listening, thinking, speaking and surprised. See [the three character studies and generation prompts](avatar-options/README.md).

## Earlier concepts

![Latch, Mote and Spool with happy and dizzy expressions](avatar-options.png)

From left to right: **Latch**, an apricot crab carrying a binder clip; **Mote**, a cream-and-indigo moth with a mint screen; **Spool**, a coral cassette with reel eyes. These are full-body choices for Windows. The small K150 uses two eyes, a blink, and animated spiral eyes on shake. The enclosure decision comes after the bench test.

Generated as one selection sheet with the built-in image generator.

**Art prompt**

Create ONE wide landscape character selection sheet for Pip, a small desktop and wearable robot. Bone-white paper background, three equally spaced columns with no frame, heading, lettering, numbers or logos. One original collectible character per column, same size, facing forward in a slight three-quarter view. Left: Latch, a shy apricot hermit crab carrying a miniature navy binder-clip shell, two tiny claws, eyes in the shell display. Center: Mote, a round cream and ink-blue lunar moth, folded scalloped wings hugging a tiny mint rectangular face screen, expressive antennae, two dark sleepy eyes. Right: Spool, a bright coral cassette-tape robot, twin spool windows doubling as curious eyes, ochre roller feet and a simple hinged handle. High quality art-directed pixel art with a restrained palette, crisp stepped silhouettes, minimal cel shading, charm readable at tiny sizes. Each column has one large idle full body and directly underneath a much smaller pair of head sprites: happy blink and dizzy spiral eyes. No other objects, no subtitles. Maintain substantial white space between characters. This is one illustration for making a design selection.
