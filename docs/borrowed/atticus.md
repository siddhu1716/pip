# Atticus as a personal memory reference

Reviewed the MIT-licensed `SaarthurR/atticus-mac` at `73822cb07b2c3404e2e6876d659a27f49f4005b4`. Its profile tests keep track of the source of a fact, update that fact when the user corrects it, and distinguish temporary instructions from durable preferences. In its shortcut tests, a successful named action can be replayed for a familiar phrase without another model call. Those tests use simulated actions. [Profile corrections](https://github.com/SaarthurR/atticus-mac/blob/73822cb07b2c3404e2e6876d659a27f49f4005b4/tests/test_profile.py) · [Shortcut replay](https://github.com/SaarthurR/atticus-mac/blob/73822cb07b2c3404e2e6876d659a27f49f4005b4/tests/test_learning_e2e.py) · [Licence](https://github.com/SaarthurR/atticus-mac/blob/73822cb07b2c3404e2e6876d659a27f49f4005b4/LICENSE)

The Windows Desk already lets a person teach “when I say my editor, open VS Code,” use the phrase through the existing app resolver and forget it later. Pip implements this locally. [Desk shortcuts](../../apps/desktop/src/Commands.tsx)

For project memory, a correction such as “that screenshot belongs to Pip” should survive reclassification of the same save. A single screenshot is evidence about that item. Store the source of a correction and let the person edit or forget it. The first iMessage acceptance test remains saving and finding one image and one reel link.
