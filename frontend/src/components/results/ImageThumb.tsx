import { useState } from "react";
import type { ImageResult } from "../../api";
import { imageUrl } from "../../config/images";
import { displayName } from "../../lib/results";

/** The picture, or a labelled placeholder when it cannot be loaded. */
export default function ImageThumb({ image, className = "" }: { image: ImageResult; className?: string }) {
  const [failed, setFailed] = useState(false);
  const url = imageUrl(image);
  const name = displayName(image.source);
  if (url && !failed) {
    return (
      <img
        src={url}
        alt={name}
        loading="lazy"
        onError={() => setFailed(true)}
        className={`object-cover ${className}`}
      />
    );
  }
  return (
    <div
      role="img"
      aria-label={`${name} (preview not available)`}
      className={`flex items-center justify-center border border-line bg-surface-muted p-2 text-center text-xs text-text-muted ${className}`}
    >
      Preview not available
    </div>
  );
}