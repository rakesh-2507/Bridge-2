import { useCallback, useEffect, useState } from "react";
import {
  getNotifications,
  getUnreadNotificationCount,
  markAllNotificationsRead,
  markNotificationRead,
} from "../api/notificationApi";
import type { NotificationItem } from "../types";
import "./NotificationCenter.css";

export default function NotificationCenter({ token }: { token: string }) {
  const [items, setItems] = useState<NotificationItem[]>([]);
  const [unreadCount, setUnreadCount] = useState(0);
  const [isOpen, setIsOpen] = useState(false);
  const [error, setError] = useState("");

  const loadNotifications = useCallback(async () => {
    try {
      const [result, unread] = await Promise.all([
        getNotifications(token),
        getUnreadNotificationCount(token),
      ]);
      setItems(result.items);
      setUnreadCount(unread);
      setError("");
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not load notifications");
    }
  }, [token]);

  useEffect(() => {
    void loadNotifications();
  }, [loadNotifications]);

  async function handleNotificationClick(item: NotificationItem) {
    if (item.is_read) return;
    try {
      await markNotificationRead(token, item.id);
      setItems(current => current.map(notification =>
        notification.id === item.id ? { ...notification, is_read: true } : notification
      ));
      setUnreadCount(count => Math.max(0, count - 1));
      setError("");
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not update notification");
    }
  }

  async function handleMarkAllRead() {
    try {
      await markAllNotificationsRead(token);
      setItems(current => current.map(item => ({ ...item, is_read: true })));
      setUnreadCount(0);
      setError("");
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not update notifications");
    }
  }

  return (
    <div className="notification-wrap">
      <button
        className={"notification-button" + (isOpen ? " is-open" : "")}
        onClick={() => {
          const next = !isOpen;
          setIsOpen(next);
          if (next) void loadNotifications();
        }}
        title="Notifications"
        aria-label={`Notifications, ${unreadCount} unread`}
        aria-expanded={isOpen}
      >
        <svg viewBox="0 0 24 24" aria-hidden="true">
          <path d="M18 8a6 6 0 0 0-12 0c0 7-3 7-3 9h18c0-2-3-2-3-9M10 21h4" />
        </svg>
        {unreadCount > 0 && <span className="notification-count">{unreadCount > 99 ? "99+" : unreadCount}</span>}
      </button>
      {isOpen && (
        <div className="notification-panel">
          <div className="notification-panel-head">
            <strong>Notifications</strong>
            {unreadCount > 0 && <button onClick={() => void handleMarkAllRead()}>Mark all read</button>}
          </div>
          {error && <p className="notification-error">{error}</p>}
          {items.length ? (
            <div className="notification-list">
              {items.map(item => (
                <button
                  key={item.id}
                  className={"notification-item" + (item.is_read ? "" : " unread")}
                  onClick={() => void handleNotificationClick(item)}
                >
                  <span className="notification-item-title">{item.title}</span>
                  <span className="notification-item-message">{item.message}</span>
                  <time>{new Date(item.created_at).toLocaleString()}</time>
                </button>
              ))}
            </div>
          ) : !error ? <div className="notification-empty">You’re all caught up.</div> : null}
        </div>
      )}
    </div>
  );
}
