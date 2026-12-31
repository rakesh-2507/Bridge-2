export type User = {
  id: string;
  full_name: string;
  email: string;
  is_active: boolean;
  system_roles: string[];
  permissions: string[];
};

export type Session = {
  access_token: string;
  expires_in: number;
  user: User;
};
