import type { MetadataRoute } from "next";

export default function manifest(): MetadataRoute.Manifest {
  return {
    name: "Engram",
    short_name: "Engram",
    description: "Your private memory and AI context",
    start_url: "/",
    scope: "/",
    display: "standalone",
    background_color: "#130e16",
    theme_color: "#130e16",
    icons: [
      { src: "/icon-192.png", sizes: "192x192", type: "image/png" },
      { src: "/icon-512.png", sizes: "512x512", type: "image/png" },
    ],
  };
}
