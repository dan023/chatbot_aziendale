import { Button } from "primereact/button";
import { Message } from "primereact/message";

import { t } from "../i18n";
import { errorText } from "./ToastProvider";

export function ErrorState({ error, onRetry }: { error: unknown; onRetry?: () => void }) {
  return (
    <div className="error-state">
      <Message severity="error" text={errorText(error)} />
      {onRetry && <Button label={t("app.retry")} icon="pi pi-refresh" text onClick={onRetry} />}
    </div>
  );
}
