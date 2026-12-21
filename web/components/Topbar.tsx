"use client";

import { useEffect, useState } from "react";
import Icon from "./Icon";
import Link from "next/link";
import { api } from "@/lib/api";

export default function Topbar({ eyebrow, title }: { eyebrow: string; title: string }) {
  const [unread, setUnread] = useState(0);
  const [admin, setAdmin] = useState(false);
  const [user, setUser] = useState<string>("");

  useEffect(() => {
    const update = (event: Event) => setUnread((event as CustomEvent<number>).detail);
    window.addEventListener("engram-notifications", update);
    api<any>("/api/v1/auth/me")
      .then((v) => {
        setUser(v.username || v.actor);
        setAdmin(v.is_admin);
        if (v.is_admin)
          api<{ unread: number }>("/api/v1/notifications")
            .then((inbox) => setUnread(inbox.unread))
            .catch(() => {});
      })
      .catch(() => {});
    return () => window.removeEventListener("engram-notifications", update);
  }, []);

  return (
    <header className="topbar">
      <div>
        <div className="eyebrow">{eyebrow}</div>
        <h1>{title}</h1>
      </div>
      <div className="row">
        {admin && (
          <Link
            className="alertLink"
            href="/notifications"
            aria-label={`Notifications, ${unread} unread`}
            title="Notifications"
          >
            <Icon name="bell" size={20} />
            {unread > 0 && <span>{unread}</span>}
          </Link>
        )}
        <div className="userChip">
          <span className="avatar" aria-hidden="true">
            {user[0]?.toUpperCase()}
          </span>
          {user}
        </div>
      </div>
    </header>
  );
}
