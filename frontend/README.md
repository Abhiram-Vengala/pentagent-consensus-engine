# Pentagent demo frontend

Node 20.9.0 or newer. React 18, Vite 6, React Router 7, TypeScript.

PowerShell, from this folder:

    npm ci
    npm run dev        # http://localhost:5173

Start the API first (port 8000). For another address, copy `.env.example` to `.env.local`.

Backup for the demo day:

    npm run build
    npm run preview    # also on port 5173; stop `npm run dev` first

Do not upgrade to Vite 7 or newer on Node 20.9.0: it needs a newer Node.
Open the app as http://localhost:5173 (not 127.0.0.1), or the API's CORS rule blocks it.
