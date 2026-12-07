import { Link } from "react-router-dom";
import { useI18n } from "@/lib/i18n";
import { Page, PageHeader } from "@/components/ui";

export default function NotFound() {
  const { t } = useI18n();
  return (
    <>
      <PageHeader title={t("notfound.title")} back />
      <Page className="text-center pt-10 space-y-4">
        <p className="text-5xl" aria-hidden>🌱</p>
        <p className="text-ink-soft">{t("notfound.title")}</p>
        <Link to="/home" className="btn-primary">{t("notfound.home")}</Link>
      </Page>
    </>
  );
}
