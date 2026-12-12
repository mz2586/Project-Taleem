"use client";
// "What works without the internet" — and the explicit "needs connection" label for the cloud-only
// generative AI teacher. The rules are lib/offline/liveFeatures.ts (pure, tested); this renders them.
//
// <LiveFeatureNotice feature="explain_another_way" /> next to a generative control says, when
// offline, that it needs the internet (and always that it is the online AI teacher), so a disabled
// control is never a mystery. <OfflineCapabilities /> is the full panel.
import { useEffect, useState } from "react";

import { useLocale } from "@/lib/i18n/useLocale";
import { currentlyOnline, watchConnectivity } from "@/lib/offline/connectivity";
import { featureState, isCloudOnly, offlineMatrix, type LiveFeature } from "@/lib/offline/liveFeatures";

export function useOnline(): boolean {
  const [online, setOnline] = useState(true);
  useEffect(() => {
    setOnline(currentlyOnline());
    return watchConnectivity(setOnline);
  }, []);
  return online;
}

export function LiveFeatureNotice({ feature, online: forced }: { feature: LiveFeature; online?: boolean }) {
  const { t } = useLocale();
  const detected = useOnline();
  const online = forced ?? detected;
  const state = featureState(feature, online);
  if (state === "needs_connection") {
    return (
      <p role="status" style={{ margin: 0, fontSize: "var(--font-size-body-min)" }}>
        <span aria-hidden="true">⊘ </span>
        {t("offlinePackages.needsConnection", { feature: t(`offlinePackages.feature.${feature}`) })}
      </p>
    );
  }
  if (isCloudOnly(feature)) {
    return <p style={{ margin: 0, fontSize: "var(--font-size-body-min)" }}>{t("offlinePackages.cloudOnly")}</p>;
  }
  return null;
}

/** The offline column of every feature (what a child can count on with no internet). */
export function OfflineCapabilities() {
  const { t } = useLocale();
  const rows = offlineMatrix(false);
  return (
    <section aria-labelledby="offline-capabilities-title" style={{ display: "grid", gap: "var(--space-2)" }}>
      <h2 id="offline-capabilities-title" style={{ margin: 0, fontSize: "var(--font-size-body-min-urdu)" }}>
        {t("offlinePackages.liveTitle")}
      </h2>
      <p style={{ margin: 0 }}>{t("offlinePackages.liveIntro")}</p>
      <ul style={{ margin: 0, paddingInlineStart: "var(--space-4)", display: "grid", gap: "var(--space-1)" }}>
        {rows.map((row) => (
          <li key={row.feature}>
            <strong>{t(`offlinePackages.feature.${row.feature}`)}</strong>
            {": "}
            {t(`offlinePackages.state.${row.state}`)}
            {row.tier === "generative" ? ` (${t("offlinePackages.cloudOnly")})` : ""}
          </li>
        ))}
      </ul>
    </section>
  );
}
