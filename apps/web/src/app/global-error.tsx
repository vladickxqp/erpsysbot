"use client";

import { useEffect } from "react";
import { nextRetry } from "@/lib/retry";

// Last resort when even the root layout fails: no translations and no styles are available here.
export default function GlobalError() {
  useEffect(() => {
    const wait = nextRetry();
    if (wait === null) return;
    const timer = window.setTimeout(() => window.location.reload(), wait);
    return () => window.clearTimeout(timer);
  }, []);

  return (
    <html lang="en">
      <body
        style={{
          margin: 0,
          minHeight: "100dvh",
          display: "flex",
          flexDirection: "column",
          alignItems: "center",
          justifyContent: "center",
          gap: 16,
          background: "#0B0C0F",
          color: "#E8EAED",
          fontFamily: "system-ui, sans-serif",
        }}
      >
        <strong style={{ letterSpacing: "0.2em" }}>VEKTOR</strong>
        <button
          type="button"
          onClick={() => window.location.reload()}
          style={{ padding: "8px 16px", borderRadius: 6, border: "1px solid #2A2D34", background: "transparent", color: "inherit", cursor: "pointer" }}
        >
          ↻
        </button>
      </body>
    </html>
  );
}
