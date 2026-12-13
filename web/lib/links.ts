// Page addresses. The app is a static build served by the local server, so pages that show one deck, run
// or game take its id from the query string (`/runs/view/?id=12`) instead of the path.

export const links = {
  deck: (id: number | string) => `/decks/view/?id=${id}`,
  run: (id: number | string) => `/runs/view/?id=${id}`,
  live: (id: number | string) => `/runs/live/?id=${id}`,
  game: (id: number | string, n: number | string) => `/runs/game/?id=${id}&n=${n}`,
  replay: (id: number | string, n: number | string) => `/runs/replay/?id=${id}&n=${n}`,
};
