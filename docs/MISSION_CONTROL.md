# Mission Control

Mission Control is the AgentForge frontend for composing tasks, following execution, reviewing evidence, and approving artifacts. The shell uses locally served Space Grotesk, Inter, and JetBrains Mono, an original orchestration-node mark, and a dark and light palette. Motion follows the system reduced-motion preference.

- **Mission Control** opens the task composer, recent task states, and recorded workspace metrics.
- **Intelligence Canvas** shows recorded stages for the active task. Drag or use the arrow keys to pan. Use zoom or Fit and select a stage to inspect its evidence. A routing skip is shown when the recorded decision establishes it.
- **Forge Studio** shows the approved specification, changed files, unified and aligned split diffs, verification outputs, and recorded review. The code view is read-only. Its timeline shows stored logs.
- **Intelligence Lab** groups benchmarks by the available filters. Select a suite to see its matched strategy chart. Archive totals span multiple experiments and are labeled accordingly.
- **Neural Telemetry** shows recorded model calls and duration bars. Estimated, partial, and unavailable usage are distinct.
- **Failure Learning** surfaces recorded incidents and keeps approval of a proposal separate from deployment. **Settings** controls local appearance and operator sign-out.

Use **Ctrl+K** or **Cmd+K** from a connected workspace to search destinations and tasks. Arrow keys move through results and Escape closes the palette. Sensitive specification, artifact, and publication actions show a confirmation dialog and retain the server-side approval requirements.

The captures use scripted model responses, real Docker verification, and bundled historical benchmark evidence. The local demo has no GitHub publication destination.

[Entry](screenshots/mission-entry.png) · [Mission Control](screenshots/mission-control.png) · [Canvas](screenshots/mission-canvas.png) · [Studio](screenshots/mission-studio.png) · [Lab](screenshots/mission-lab.png) · [Telemetry](screenshots/mission-telemetry.png) · [Failure Learning](screenshots/mission-learning.png) · [Mobile](screenshots/mission-mobile.png)

Run the [local demo](INSTALL.md) to reproduce the workflow. The [browser evidence](evidence/mission-control-browser.json) records the checked destinations, approval boundaries, keyboard interaction, and viewport results.

The TypeScript check and production build passed. The existing backend suite passed 108 tests, including local Docker security checks and mocked Gateway tests. Chrome exercised ten destinations with zero uncaught browser exceptions. The Mission Control overview showed no page-level horizontal overflow at 390, 768, 1280, 1440, or 1920 pixels.
