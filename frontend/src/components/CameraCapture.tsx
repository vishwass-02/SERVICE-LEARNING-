import { useCallback, useEffect, useRef, useState } from "react";
import { Camera, Flashlight, FlashlightOff, X } from "lucide-react";
import { useI18n } from "@/lib/i18n";

/**
 * Full-screen in-app camera (rear camera) with a square framing guide.
 * The captured photo is cropped to the guide, which matches the model's centre-square input,
 * and keeps distracting background out. Falls back to the phone's own camera app on any error.
 */
const GUIDE = 0.78;   // guide side as a fraction of the shorter screen side

export default function CameraCapture({ onCapture, onClose, onFallback }: {
  onCapture: (blob: Blob) => void;
  onClose: () => void;
  onFallback: (reason: "denied" | "unavailable") => void;
}) {
  const { t } = useI18n();
  const videoRef = useRef<HTMLVideoElement>(null);
  const boxRef = useRef<HTMLDivElement>(null);
  const streamRef = useRef<MediaStream | null>(null);
  const [ready, setReady] = useState(false);
  const [torch, setTorch] = useState<boolean | null>(null);   // null = not supported
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        const stream = await navigator.mediaDevices.getUserMedia({
          audio: false,
          video: { facingMode: { ideal: "environment" }, width: { ideal: 1920 }, height: { ideal: 1080 } },
        });
        if (cancelled) { stream.getTracks().forEach((tr) => tr.stop()); return; }
        streamRef.current = stream;
        const v = videoRef.current!;
        v.srcObject = stream;
        await v.play();
        const caps = stream.getVideoTracks()[0]?.getCapabilities?.() as (MediaTrackCapabilities & { torch?: boolean }) | undefined;
        if (caps?.torch) setTorch(false);
        setReady(true);
      } catch (e) {
        if (!cancelled) onFallback((e as DOMException)?.name === "NotAllowedError" ? "denied" : "unavailable");
      }
    })();
    return () => { cancelled = true; streamRef.current?.getTracks().forEach((tr) => tr.stop()); };
  }, [onFallback]);

  const toggleTorch = async () => {
    const track = streamRef.current?.getVideoTracks()[0];
    if (!track || torch === null) return;
    try {
      await track.applyConstraints({ advanced: [{ torch: !torch } as MediaTrackConstraintSet] });
      setTorch(!torch);
    } catch { setTorch(null); }
  };

  const capture = useCallback(() => {
    const v = videoRef.current, box = boxRef.current;
    if (!v || !box || !v.videoWidth) return;
    setBusy(true);
    // Map the on-screen guide (video shown with object-fit: cover) back to video pixels.
    const cw = box.clientWidth, ch = box.clientHeight, vw = v.videoWidth, vh = v.videoHeight;
    const scale = Math.max(cw / vw, ch / vh);
    const side = Math.round((Math.min(cw, ch) * GUIDE) / scale);
    const sx = Math.round((vw - side) / 2), sy = Math.round((vh - side) / 2);
    const canvas = document.createElement("canvas");
    canvas.width = side; canvas.height = side;
    canvas.getContext("2d")!.drawImage(v, sx, sy, side, side, 0, 0, side, side);
    canvas.toBlob((b) => { setBusy(false); if (b) onCapture(b); }, "image/jpeg", 0.92);
  }, [onCapture]);

  return (
    <div className="fixed inset-0 z-50 bg-black text-white flex flex-col" role="dialog" aria-modal="true" aria-label={t("scan.take_photo")}>
      <div ref={boxRef} className="relative flex-1 overflow-hidden">
        <video ref={videoRef} playsInline muted className="absolute inset-0 h-full w-full object-cover" data-testid="camera-video" />
        {/* Framing guide: darken outside the square, bright corners inside. */}
        <div className="absolute inset-0 grid place-items-center pointer-events-none">
          <div className="relative rounded-3xl" style={{ width: `${GUIDE * 100}vmin`, height: `${GUIDE * 100}vmin`, boxShadow: "0 0 0 100vmax rgba(0,0,0,0.45)" }}>
            {["top-0 left-0 border-t-4 border-l-4 rounded-tl-3xl", "top-0 right-0 border-t-4 border-r-4 rounded-tr-3xl",
              "bottom-0 left-0 border-b-4 border-l-4 rounded-bl-3xl", "bottom-0 right-0 border-b-4 border-r-4 rounded-br-3xl"].map((c) => (
              <span key={c} className={`absolute h-10 w-10 border-leaf ${c}`} />
            ))}
          </div>
        </div>
        <p className="absolute top-0 inset-x-0 pt-safe text-center text-base font-semibold drop-shadow px-16 py-4">{t("camera.hint")}</p>
        <button onClick={onClose} className="absolute top-0 left-0 m-2 mt-[max(0.5rem,env(safe-area-inset-top))] h-12 w-12 grid place-items-center rounded-full bg-black/40" aria-label={t("common.cancel")}>
          <X aria-hidden />
        </button>
        {!ready && <p className="absolute inset-0 grid place-items-center text-white/80">{t("common.loading")}</p>}
      </div>
      <div className="h-32 pb-safe flex items-center justify-around bg-black">
        <span className="w-14" />
        <button onClick={capture} disabled={!ready || busy} aria-label={t("camera.capture")} data-testid="shutter"
          className="h-20 w-20 rounded-full bg-white grid place-items-center ring-4 ring-white/40 disabled:opacity-40 active:scale-95 transition-transform">
          <Camera className="text-forest" size={32} aria-hidden />
        </button>
        {torch === null ? <span className="w-14" /> : (
          <button onClick={toggleTorch} className="h-14 w-14 grid place-items-center rounded-full bg-white/15" aria-label={t("camera.torch")} aria-pressed={torch}>
            {torch ? <FlashlightOff aria-hidden /> : <Flashlight aria-hidden />}
          </button>
        )}
      </div>
    </div>
  );
}
