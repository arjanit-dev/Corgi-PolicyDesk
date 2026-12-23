import Image from "next/image";

import { cn } from "@/lib/utils";

/** Corgi logo (from corgi.com), used for this Corgi work-trial build of PolicyDesk. */
export function CorgiLogo({ className, inverted }: { className?: string; inverted?: boolean }) {
  return (
    <Image
      src="/brand/corgi-logo.svg"
      alt="Corgi"
      width={83}
      height={24}
      unoptimized
      priority
      className={cn("h-6 w-auto", inverted && "brightness-0 invert", className)}
    />
  );
}

