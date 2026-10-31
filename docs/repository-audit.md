# Repository consistency audit

Reviewed 31 October 2026 against the current application. File age alone is not a compatibility issue: working routes, configuration and generated declarations are retained. Unused stubs are removed rather than refreshed cosmetically.

| File | Decision | Reason |
| --- | --- | --- |
| `AGENTS.md` | Retained | Current documentation and verification requirements. |
| `ai/README.md` | Deleted | Duplicate placeholder directory; chat is implemented in backend/app/scene_services.py. |
| `backend/app/__init__.py` | Retained | Python package marker. |
| `backend/app/blender_export.py` | Deleted | Unreferenced conversion helper; the active reconstruction pipeline exports without it. |
| `database/README.md` | Deleted | Incorrect storage location; the implemented SQLite store uses backend/state. |
| `frontend/app/api/chat/route.ts` | Retained | Uses the current authenticated same-origin proxy helper. |
| `frontend/app/api/floor-plan/[id]/route.ts` | Retained | Current async route params and binary proxy. |
| `frontend/app/api/jobs/[id]/route.ts` | Retained | Matches the current durable job endpoint. |
| `frontend/app/api/library/route.ts` | Retained | Proxies current library metadata without reshaping it. |
| `frontend/app/api/model/[id]/route.ts` | Retained | Preserves structure/version metadata and checks available assets. |
| `frontend/app/api/models/[id]/[asset]/route.ts` | Retained | Explicit allowed asset names and current backend proxy. |
| `frontend/app/api/objects/[id]/route.ts` | Retained | Still supports persisted scene analysis; distinct from structured workflow objects. |
| `frontend/app/api/reconstruct/route.ts` | Retained | Forwards reconstruction query parameters to the active endpoint. |
| `frontend/app/api/report/[id]/route.ts` | Retained | Exports the application scene PDF, not an academic report generator. |
| `frontend/app/api/scene/[id]/route.ts` | Retained | Supports eligible persisted scene-analysis records. |
| `frontend/app/api/upload/route.ts` | Retained | Forwards multipart capture uploads to backend validation. |
| `frontend/app/globals.css` | Retained | Matches the current viewer theme and utility classes. |
| `frontend/app/layout.tsx` | Updated | Project metadata now describes reconstruction, simulation and robotics. |
| `frontend/app/library/page.tsx` | Updated | Structure-aware labels and links; sign-in handling on HTTP 401. |
| `frontend/components/scan-scene-panel.tsx` | Updated | Accurate analysis errors, reset/cancellation on model changes, and prediction provenance. |
| `frontend/next-env.d.ts` | Retained | Next.js-generated declarations; do not manually edit. |
| `frontend/next.config.mjs` | Retained | Compatible with the installed Next.js build and phone development origin. |
| `frontend/postcss.config.js` | Retained | Matches the installed Tailwind/PostCSS toolchain. |
| `frontend/tailwind.config.ts` | Retained | Covers current app/component classes and theme. |
| `frontend/tsconfig.json` | Retained | Strict configuration passes the current production build. |
| `reconstruction/README.md` | Deleted | Placeholder directed implementation to the wrong folder; current code is backend/app/reconstruction.py. |
| `tests/smoke_test.py` | Updated | Supports empty installations and generated-structure evidence while keeping strict optional model/chat checks. |
| `tests/test_capture_motion.py` | Retained | Still exercises the active motion, tracking, source-image and geometry-support checks. |
| `vision/README.md` | Deleted | Placeholder service is superseded by implemented backend recognition/refinement modules. |

## Verification

The affected backend library endpoint and smoke-check behavior have regression coverage in `tests/test_project_audit.py`. The existing capture-motion and workflow checks exercise retained behavior. The frontend production build and backend compilation passed. The scene PDF endpoint is an application feature and remains separate from local academic authoring tools.
