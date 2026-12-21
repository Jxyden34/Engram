const paths = {
  Library: "M4 4v16M9 4v16M14 5l5-1 3 15-5 1z",
  Workspace: "M3 7h18v13H3z M8 7V4h8v3 M3 12q9 4 18 0 M12 12v3",
  "Capture & review": "M3 12l4-8h10l4 8v7H3z M3 12h5l2 3h4l2-3h5",
  System: "M3 5h18v13H3z M8 21h8 M12 18v3 M6 12h3l2-4 3 7 2-3h2",
  settings: "M4 7h4m4 0h8M4 17h9m4 0h3 M8 7a2 2 0 1 0 4 0 2 2 0 1 0-4 0 M13 17a2 2 0 1 0 4 0 2 2 0 1 0-4 0",
  logout: "M10 4H4v16h6 M9 12h12m-5-5 5 5-5 5",
  bell: "M5 10a7 7 0 0 1 14 0v3l2 4H3l2-4z M10 20q2 2 4 0",
  graph:
    "M4 7a3 3 0 1 0 6 0 3 3 0 1 0-6 0 M15 6a2 2 0 1 0 4 0 2 2 0 1 0-4 0 M10 17a3 3 0 1 0 6 0 3 3 0 1 0-6 0 M10 7l5-1M9 10l3 4m2 0 3-6",
  arrow: "M5 12h14m-6-6 6 6-6 6",
  next: "M9 6l6 6-6 6",
  back: "M15 6l-6 6 6 6",
  down: "M6 9l6 6 6-6",
  memory: "M2 8l10-5 10 5-10 5z M2 12l10 5 10-5 M2 16l10 5 10-5",
  document: "M5 3h9l5 5v13H5z M14 3v6h5 M9 13h6m-6 4h4",
  key: "M10 14a6 6 0 1 0 0-4L3 17v4h4v-3h3z M16 8h.1",
  clients: "M3 4h18v13H3z M8 21h8 M12 17v4 M9 8l-2 2 2 2m6-4 2 2-2 2",
  access: "M12 3l8 3v6q0 5-8 9-8-4-8-9V6z M9 12l2 2 4-4",
  activity: "M2 12h5l3-8 4 16 3-8h5",
  menu: "M4 6h16M4 12h16M4 18h16",
  close: "M6 6l12 12M18 6 6 18",
  check: "M5 12l4 4L19 6",
};

export type IconName = keyof typeof paths;

export default function Icon({ name, size = 18 }: { name: IconName; size?: number }) {
  return (
    <svg
      aria-hidden="true"
      width={size}
      height={size}
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.7"
      strokeLinecap="round"
      strokeLinejoin="round"
    >
      <path d={paths[name]} />
    </svg>
  );
}
