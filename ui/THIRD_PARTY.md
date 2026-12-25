# Third-party parts in RT's window

Everything here is bundled, so the window works offline. The full licence texts are in
`public/licences/`, which is copied into every build.

| Part | Version | Used for | Licence | Source |
|---|---|---|---|---|
| Anek Latin, Anek Gujarati, Anek Devanagari | npm packages 5.3.1, 5.3.1, 6.0.0 | All text and the orb's letters | SIL Open Font License 1.1 | <https://github.com/EkType/Anek>, files from `@fontsource-variable/anek-*` |
| React, React DOM | 19 | The interface | MIT | <https://github.com/facebook/react> |
| Motion | 15 | Card and message animations | MIT | <https://github.com/motiondivision/motion> |
| Tailwind CSS | 4 | Styles, generated during the build | MIT | <https://github.com/tailwindlabs/tailwindcss> |

Exact values in approvals use Cascadia Mono or Consolas, which come with Windows and are not bundled.

**Copied components: none.** The orb, icons and all components were written for this project. The
design references could not be opened on 2026-12-25: motion-primitives.com refused the request,
ui.watermelon.sh was not found, and haikei.app showed an expired-domain notice.
