# Mintu overlay hit testing

Reviewed upstream revision `4dd0d2e31340395c57ad82088af2fcc726e0c1eb`. The frontend measures interactive DOM elements, updates their hit rectangles when layout changes and sends them to the native window bridge. This lets the visible part of a transparent overlay receive a click while the underlying application remains usable elsewhere. [Hit tester](https://github.com/HuseynDeveloper/Mintu/blob/4dd0d2e31340395c57ad82088af2fcc726e0c1eb/src/core/HitTester.ts) · [MIT licence](https://github.com/HuseynDeveloper/Mintu/blob/4dd0d2e31340395c57ad82088af2fcc726e0c1eb/LICENSE)

For the Dock, derive hit regions from Pip's own five actions and window scale. Test click-through outside the pill and keyboard dismissal on both desktops. Measure Pip's idle CPU with Sprout visible. The screenshot workflow can ship to the development worktree before the overlay is ported. No source, artwork or performance claim was imported.
