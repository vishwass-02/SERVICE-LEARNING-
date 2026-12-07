import { lazy, Suspense, useCallback, useEffect, useMemo, useRef, useState, type ChangeEvent } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";
import { Camera, ImagePlus, Lightbulb, Loader2, RotateCcw } from "lucide-react";
import clsx from "clsx";
import { useI18n } from "@/lib/i18n";
import { CROP_EMOJI, crops, type CropId } from "@/lib/kb";
import { prepareImage, type PreparedImage } from "@/lib/image";
import { api, ApiError } from "@/services/api";
import { useAsync } from "@/hooks/useAsync";
import { Notice, Page, PageHeader } from "@/components/ui";
import { isNative, nativePickPhoto, nativeTakePhoto } from "@/lib/native";

const CameraCapture = lazy(() => import("@/components/CameraCapture"));
const hasLiveCamera = () => typeof navigator !== "undefined" && !!navigator.mediaDevices?.getUserMedia;

type Phase = "idle" | "checking" | "ready" | "sending";

export default function Scan() {
  const { t, pick } = useI18n();
  const nav = useNavigate();
  const [params] = useSearchParams();
  const plants = useAsync(() => api.listPlants());

  const presetPlant = params.get("plant");
  const [crop, setCrop] = useState<CropId | null>((params.get("crop") as CropId) || null);
  const [plantId, setPlantId] = useState<string | null>(presetPlant);
  const [img, setImg] = useState<PreparedImage | null>(null);
  const [phase, setPhase] = useState<Phase>("idle");
  const [error, setError] = useState<string | null>(null);
  const cameraRef = useRef<HTMLInputElement>(null);
  const galleryRef = useRef<HTMLInputElement>(null);
  const [cameraOpen, setCameraOpen] = useState(false);
  const [cameraNote, setCameraNote] = useState<string | null>(null);

  // A plant opened from its QR/record fixes the crop.
  useEffect(() => {
    const p = plants.data?.find((x) => x.id === presetPlant);
    if (p) setCrop(p.crop_id);
  }, [plants.data, presetPlant]);

  const handleBlob = useCallback(async (blob: Blob) => {
    setError(null); setPhase("checking");
    try {
      const prepared = await prepareImage(blob);
      setImg(prepared); setPhase("ready");
    } catch {
      setError(t("common.retry")); setPhase("idle");
    }
  }, [t]);

  const onFile = async (e: ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    e.target.value = "";                       // allow re-picking the same file
    if (file) await handleBlob(file);
  };

  // In-app camera first (framing guide, torch); the phone's camera app if that isn't possible.
  const openCamera = async () => {
    setCameraNote(null);
    if (isNative()) {                         // app: the phone's own camera app (handles rotation, permissions)
      try { const b = await nativeTakePhoto(); if (b) await handleBlob(b); }
      catch { setCameraNote(t("camera.denied")); }
      return;
    }
    if (hasLiveCamera()) setCameraOpen(true);
    else cameraRef.current?.click();
  };
  const openGallery = async () => {
    if (isNative()) {
      try { const b = await nativePickPhoto(); if (b) await handleBlob(b); }
      catch { setError(t("common.retry")); }
      return;
    }
    galleryRef.current?.click();
  };
  const onCameraFallback = useCallback((reason: "denied" | "unavailable") => {
    setCameraOpen(false);
    setCameraNote(reason === "denied" ? t("camera.denied") : t("camera.unavailable"));
  }, [t]);
  const onCaptured = useCallback((blob: Blob) => { setCameraOpen(false); void handleBlob(blob); }, [handleBlob]);

  const submit = async () => {
    if (!img || !crop) return;
    setPhase("sending");
    try {
      const scan = await api.predict({ crop, image: img.blob, thumb: img.dataUrl, plantId });
      nav(`/result/${scan.id}`, { replace: true });
    } catch (e) {
      const code = e instanceof ApiError ? e.code : "";
      setError(code === "RATE_LIMITED" ? t("scan.rate_limited")
        : code === "IMAGE_TOO_SMALL" ? t("quality.too_small")
        : e instanceof ApiError && e.message ? e.message : t("common.error"));
      setPhase("ready");
    }
  };

  const previewUrl = useMemo(() => (img ? URL.createObjectURL(img.blob) : null), [img]);
  useEffect(() => () => { if (previewUrl) URL.revokeObjectURL(previewUrl); }, [previewUrl]);

  const reset = () => { setImg(null); setPhase("idle"); setError(null); };
  const cropPlants = plants.data?.filter((p) => p.crop_id === crop) ?? [];

  return (
    <>
      <PageHeader title={t("scan.title")} back="/home" />
      <Page>
        <section className="space-y-2">
          <h2 className="font-semibold">{t("scan.step_crop")}</h2>
          <div className="grid grid-cols-3 gap-2" role="radiogroup" aria-label={t("scan.step_crop")}>
            {crops.map((c) => (
              <button
                key={c.id}
                role="radio"
                aria-checked={crop === c.id}
                disabled={!!presetPlant && crop !== c.id}
                onClick={() => { setCrop(c.id); setPlantId(null); }}
                className={clsx(
                  "card min-h-[76px] flex flex-col items-center justify-center gap-1 text-sm font-semibold disabled:opacity-40",
                  crop === c.id && "border-2 border-forest bg-forest-50",
                )}
              >
                <span className="text-2xl" aria-hidden>{CROP_EMOJI[c.id]}</span>{pick(c.names)}
              </button>
            ))}
          </div>
        </section>

        <section className="space-y-3">
          <h2 className="font-semibold">{t("scan.step_photo")}</h2>

          {phase === "idle" && (
            <>
              <div className="card p-4 bg-forest-50 border-forest-100">
                <p className="flex items-center gap-2 font-semibold text-forest mb-2"><Lightbulb size={18} aria-hidden />{t("scan.tips_title")}</p>
                <ul className="text-sm text-ink-soft space-y-1 list-disc pl-5">
                  <li>{t("scan.tip1")}</li><li>{t("scan.tip2")}</li><li>{t("scan.tip3")}</li>
                </ul>
              </div>
              {!crop && <p className="text-sm text-warn">{t("scan.pick_crop_first")}</p>}
              <button className="btn-primary w-full text-lg h-14" disabled={!crop} onClick={() => void openCamera()}>
                <Camera aria-hidden /> {t("scan.take_photo")}
              </button>
              {cameraNote && (
                <Notice tone="warn">
                  {cameraNote}{" "}
                  <button className="underline font-semibold" onClick={() => cameraRef.current?.click()}>{t("camera.use_native")}</button>
                </Notice>
              )}
              <button className="btn-secondary w-full" disabled={!crop} onClick={() => void openGallery()}>
                <ImagePlus size={20} aria-hidden /> {t("scan.from_gallery")}
              </button>
              {/* capture="environment" opens the rear camera directly on Android and iOS. */}
              <input ref={cameraRef} type="file" accept="image/*" capture="environment" className="hidden" onChange={onFile} data-testid="camera-input" />
              <input ref={galleryRef} type="file" accept="image/*" className="hidden" onChange={onFile} data-testid="gallery-input" />
            </>
          )}

          {phase === "checking" && (
            <div className="card p-8 flex items-center justify-center gap-2 text-ink-soft" role="status">
              <Loader2 className="animate-spin" aria-hidden /> {t("scan.checking")}
            </div>
          )}

          {img && (phase === "ready" || phase === "sending") && (
            <>
              <div className="card overflow-hidden">
                <img src={previewUrl ?? undefined} alt="" className="w-full max-h-[50vh] object-contain bg-ink" />
              </div>
              {img.issue && <Notice tone="warn">{t(`quality.${img.issue}` as const)}</Notice>}

              {cropPlants.length > 0 && (
                <label className="block space-y-1.5">
                  <span className="label">{t("scan.link_plant")}</span>
                  <select className="input" value={plantId ?? ""} onChange={(e) => setPlantId(e.target.value || null)} disabled={!!presetPlant}>
                    <option value="">{t("scan.no_plant")}</option>
                    {cropPlants.map((p) => <option key={p.id} value={p.id}>{p.label}</option>)}
                  </select>
                </label>
              )}

              {img.issue ? (
                <>
                  <button className="btn-primary w-full text-lg h-14" onClick={reset}><RotateCcw aria-hidden /> {t("scan.retake")}</button>
                  {img.issue !== "too_small" && (
                    <button className="btn-ghost w-full text-sm" onClick={submit} disabled={phase === "sending"}>{t("scan.use_photo")}</button>
                  )}
                </>
              ) : (
                <>
                  <button className="btn-primary w-full text-lg h-14" onClick={submit} disabled={phase === "sending"}>
                    {phase === "sending" ? <><Loader2 className="animate-spin" aria-hidden /> {t("scan.analysing")}</> : t("scan.use_photo")}
                  </button>
                  <button className="btn-ghost w-full" onClick={reset} disabled={phase === "sending"}><RotateCcw size={18} aria-hidden /> {t("scan.retake")}</button>
                </>
              )}
            </>
          )}
          {error && <Notice tone="danger">{error}</Notice>}
          {cameraOpen && (
            <Suspense fallback={<div className="fixed inset-0 z-50 bg-black" />}>
              <CameraCapture onCapture={onCaptured} onClose={() => setCameraOpen(false)} onFallback={onCameraFallback} />
            </Suspense>
          )}
        </section>
      </Page>
    </>
  );
}
