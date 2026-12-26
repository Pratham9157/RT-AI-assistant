# Third-party parts in RT's window

Everything here is bundled, so the window works offline. The full licence texts are in
`public/licences/`, which is copied into every build.

| Part | Version | Used for | Licence | Source |
|---|---|---|---|---|
| Anek Latin, Anek Gujarati, Anek Devanagari | npm packages 5.3.1, 5.3.1, 6.0.0 | All text | SIL Open Font License 1.1 | <https://github.com/EkType/Anek>, files from `@fontsource-variable/anek-*` |
| React, React DOM | 19 | The interface | MIT | <https://github.com/facebook/react> |
| Motion | 15 | Animations of everything except RT's grains | MIT | <https://github.com/motiondivision/motion> |
| Tailwind CSS | 4 | Styles, generated during the build | MIT | <https://github.com/tailwindlabs/tailwindcss> |

Exact values in approvals use Cascadia Mono or Consolas, which come with Windows and are not bundled.

## Adapted components

The ideas and parts of the code of these components come from two open-source collections. Each one was
rewritten for RT: real buttons and sliders, keyboard use, names for screen readers, reduced motion, and no
extra packages. Their licence texts are in `public/licences/` too.

| In RT (`src/components/`) | Adapted from | Collection, licence |
|---|---|---|
| `AnimatedText.tsx`, also used in `Countdown.tsx` | Text Scramble, Text Effect, Sliding Number | [Motion Primitives](https://github.com/ibelick/motion-primitives), MIT |
| `Dock.tsx` | Dock | Motion Primitives |
| `Examples.tsx` | Infinite Slider | Motion Primitives |
| `Orbit.tsx` | Spinning Text | Motion Primitives |
| `Working.tsx`, and `shimmer` in `src/style.css` | Text Shimmer | Motion Primitives |
| `.trail` in `src/style.css`, around a question and the stage | Border Trail | Motion Primitives |
| `Dial.tsx` | Rotary Knob, Brightness Slider | [Watermelon UI](https://github.com/WatermelonCorp/watermelon-platform), MIT |
| `MyDay.tsx`, and the pile behind the stage in `Conversation.tsx` | Card Stack, and Workflow Button in `MyDay.tsx` | Watermelon UI |
| `AiPicker.tsx`, and the glowing text box in `CommandBar.tsx` | AI Input | Watermelon UI |
| `Tabs.tsx` | Fluid Tabs | Watermelon UI |

RT's grains, waves, drawings and icons were made for this project.
