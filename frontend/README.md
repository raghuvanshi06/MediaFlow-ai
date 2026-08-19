# MediaFlow AI — frontend

Next.js App Router UI. Also acts as the BFF: the browser talks only to this
app, and it proxies to FastAPI server-side so the backend address and all
secrets stay off the client.

## Layout

```
src/
├── app/
│   ├── page.tsx              /                    Dashboard
│   ├── news/                 /news                News intelligence
│   ├── opportunities/        /opportunities       Opportunity feed
│   ├── workspace/[id]/       /workspace/{id}      AI workspace
│   ├── history/              /history             Package history
│   ├── settings/             /settings            Config and status
│   └── api/[...path]/        BFF proxy to FastAPI (Phase 16)
├── components/               ui/ primitives + feature components
└── lib/api/                  generated API types, query/mutation hooks
```

## Conventions

- **No secret ever lives in a `NEXT_PUBLIC_*` variable.** `BACKEND_URL` and
  `INTERNAL_API_SECRET` are server-side only and read exclusively inside the
  proxy route.
- **API types are generated from the backend's OpenAPI schema**, never hand
  written, so a backend field change breaks the frontend build immediately.
- **Design tokens live once** in `src/app/globals.css`. Components read them;
  no component picks its own score colours.
- Desktop-first, information-dense, dark only. Minimal motion.

## Commands

```powershell
npm install
npm run dev        # http://127.0.0.1:3000
npm run typecheck
npm run lint
npm run build
```

Route files are placeholders until Phase 15.
