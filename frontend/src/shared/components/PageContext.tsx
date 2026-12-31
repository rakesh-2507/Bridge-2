import type { ReactNode } from "react";

export default function PageContext({ title }: { title: string }) {
  return <div className="page-context">Workspace <span>/</span> <strong>{title}</strong></div>;
}
