import TemplatesPage from "./TemplatesPage";

export default function TemplateCreatePage({ token }: { token: string }) {
  return <TemplatesPage token={token} creationOnly />;
}
