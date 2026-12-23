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

/** PolicyDesk mark: a shield on navy with an orange "ledger line". */
export function BrandMark({ className }: { className?: string }) {
  return (
    <svg viewBox="0 0 32 32" aria-hidden="true" className={cn("size-8", className)}>
      <rect width="32" height="32" rx="8" fill="#0f2340" />
      <path
        d="M16 6.5 24 9.4v6.1c0 5-3.3 8.6-8 10-4.7-1.4-8-5-8-10V9.4l8-2.9Z"
        fill="none"
        stroke="#fff"
        strokeWidth="1.8"
        strokeLinejoin="round"
      />
      <path d="M12.2 15.6h7.6" stroke="#e8672b" strokeWidth="2.2" strokeLinecap="round" />
      <path d="M12.2 19.2h4.6" stroke="#fff" strokeOpacity=".55" strokeWidth="1.8" strokeLinecap="round" />
    </svg>
  );
}
