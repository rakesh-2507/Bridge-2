export type NotificationItem = {
  id: string;
  event_type: string;
  title: string;
  message: string;
  project_id: string | null;
  is_read: boolean;
  created_at: string;
};
