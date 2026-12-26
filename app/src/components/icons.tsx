import type { SVGProps } from 'react'

type IconProps = SVGProps<SVGSVGElement> & {
  size?: number
}

const STROKE = {
  fill: 'none',
  stroke: 'currentColor',
  strokeWidth: 1.4,
  strokeLinecap: 'round',
  strokeLinejoin: 'round',
} as const

function Svg({ size = 16, children, ...rest }: IconProps & { children: React.ReactNode }) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 16 16"
      aria-hidden="true"
      {...rest}
    >
      {children}
    </svg>
  )
}

export function HomeIcon(props: IconProps) {
  return (
    <Svg {...props}>
      <path d="M 8 1.28 L 14.72 8.32 L 1.28 8.32 Z" {...STROKE} />
      <rect x="2.88" y="8.32" width="10.24" height="6.4" {...STROKE} />
      <rect x="6.08" y="10.56" width="3.84" height="4.16" {...STROKE} />
    </Svg>
  )
}

export function GalleryIcon(props: IconProps) {
  return (
    <Svg {...props}>
      <rect x="0.96" y="0.96" width="6.24" height="6.24" {...STROKE} />
      <rect x="8.8" y="0.96" width="6.24" height="6.24" {...STROKE} />
      <rect x="0.96" y="8.8" width="6.24" height="6.24" {...STROKE} />
      <rect x="8.8" y="8.8" width="6.24" height="6.24" {...STROKE} />
    </Svg>
  )
}

export function ImportIcon(props: IconProps) {
  return (
    <Svg {...props}>
      <line x1="8" y1="1.92" x2="8" y2="12.16" {...STROKE} />
      <line x1="8" y1="1.92" x2="4" y2="5.92" {...STROKE} />
      <line x1="8" y1="1.92" x2="12" y2="5.92" {...STROKE} />
      <line x1="2.4" y1="14.08" x2="13.6" y2="14.08" {...STROKE} />
    </Svg>
  )
}

export function DuplicateIcon(props: IconProps) {
  return (
    <Svg {...props}>
      <rect x="4.48" y="0.96" width="9.92" height="9.92" {...STROKE} />
      <rect x="1.28" y="4.48" width="9.92" height="9.92" {...STROKE} />
    </Svg>
  )
}

export function BlurIcon(props: IconProps) {
  return (
    <Svg {...props}>
      <circle cx="8" cy="8" r="2.56" {...STROKE} />
      <circle cx="8" cy="8" r="5.44" {...STROKE} />
      <circle cx="8" cy="8" r="7.5" {...STROKE} strokeDasharray="2 2" />
    </Svg>
  )
}

export function TinyFileIcon(props: IconProps) {
  return (
    <Svg {...props}>
      <path
        d="M 2.24 0.64 L 10.24 0.64 L 13.76 4.16 L 13.76 15.36 L 2.24 15.36 Z"
        {...STROKE}
      />
      <polyline points="10.24,0.64 10.24,4.16 13.76,4.16" {...STROKE} />
      <line x1="4.16" y1="7.68" x2="11.52" y2="7.68" {...STROKE} />
      <line x1="4.16" y1="9.6" x2="11.52" y2="9.6" {...STROKE} />
      <line x1="4.16" y1="11.52" x2="8.96" y2="11.52" {...STROKE} />
    </Svg>
  )
}

export function SimilarIcon(props: IconProps) {
  return (
    <Svg {...props}>
      <rect x="0.96" y="0.96" width="4.8" height="4.8" {...STROKE} />
      <rect x="7.04" y="0.96" width="4.8" height="4.8" {...STROKE} />
      <rect x="0.96" y="7.04" width="4.8" height="4.8" {...STROKE} />
      <rect x="7.04" y="7.04" width="4.8" height="4.8" {...STROKE} />
    </Svg>
  )
}

export function ManualSortIcon(props: IconProps) {
  return (
    <Svg {...props}>
      <rect x="1.28" y="1.28" width="13.44" height="13.44" {...STROKE} />
      <polyline points="3.84,8.32 7.04,11.52 12.16,4.8" {...STROKE} />
    </Svg>
  )
}

export function AiIcon(props: IconProps) {
  return (
    <Svg {...props}>
      <path
        d="M 8 0.96 L 9.76 6.24 L 15.04 8 L 9.76 9.76 L 8 15.04 L 6.24 9.76 L 0.96 8 L 6.24 6.24 Z"
        fill="currentColor"
      />
    </Svg>
  )
}

export function TrashIcon(props: IconProps) {
  return (
    <Svg {...props}>
      <line x1="1.6" y1="4.16" x2="14.4" y2="4.16" {...STROKE} />
      <rect x="2.88" y="4.8" width="10.24" height="9.92" {...STROKE} />
      <line x1="6.08" y1="1.6" x2="9.92" y2="1.6" {...STROKE} />
      <line x1="6.08" y1="1.6" x2="5.12" y2="4.16" {...STROKE} />
      <line x1="9.92" y1="1.6" x2="10.88" y2="4.16" {...STROKE} />
      <line x1="6.4" y1="6.72" x2="6.4" y2="13.44" {...STROKE} />
      <line x1="9.6" y1="6.72" x2="9.6" y2="13.44" {...STROKE} />
    </Svg>
  )
}

/**
 * 設定（歯車）。
 * 以前は中心円＋放射状の線で描いていたため、小さいサイズでは光条＝明暗切替
 * アイコンに見えていた。歯を持つ閉じた輪郭にして歯車と分かるようにする。
 */
export function SettingsIcon(props: IconProps) {
  return (
    <Svg {...props}>
      <path
        d="M6.58 3.21 L6.89 1.39 L9.11 1.39 L9.42 3.21 L10.39 3.61 L11.89 2.55 L13.45 4.11 L12.39 5.61 L12.79 6.58 L14.61 6.89 L14.61 9.11 L12.79 9.42 L12.39 10.39 L13.45 11.89 L11.89 13.45 L10.39 12.39 L9.42 12.79 L9.11 14.61 L6.89 14.61 L6.58 12.79 L5.61 12.39 L4.11 13.45 L2.55 11.89 L3.61 10.39 L3.21 9.42 L1.39 9.11 L1.39 6.89 L3.21 6.58 L3.61 5.61 L2.55 4.11 L4.11 2.55 L5.61 3.61 Z"
        {...STROKE}
      />
      <circle cx="8" cy="8" r="2.4" {...STROKE} />
    </Svg>
  )
}

export function CleanupIcon(props: IconProps) {
  return (
    <Svg {...props}>
      <path d="M 4.16 7.04 L 4.16 14.4 L 11.84 14.4 L 11.84 7.04" {...STROKE} />
      <line x1="2.56" y1="7.04" x2="13.44" y2="7.04" {...STROKE} />
      <path d="M 6.4 7.04 L 6.4 4.48 C 6.4 2.88 7.04 1.6 8 1.6 C 8.96 1.6 9.6 2.88 9.6 4.48 L 9.6 7.04" {...STROKE} />
    </Svg>
  )
}

export function ResetIcon(props: IconProps) {
  return (
    <Svg {...props}>
      <path d="M 13.28 8 A 5.28 5.28 0 1 1 11.36 4.05" {...STROKE} />
      <polyline points="11.2,1.28 11.36,4.05 14.13,3.89" {...STROKE} />
    </Svg>
  )
}

export function FolderCheckIcon(props: IconProps) {
  return (
    <Svg {...props}>
      <path d="M2 4.5A1.5 1.5 0 0 1 3.5 3h3l1.4 1.6H12.5A1.5 1.5 0 0 1 14 6.1v5.4a1.5 1.5 0 0 1-1.5 1.5h-9A1.5 1.5 0 0 1 2 11.5v-7Z" {...STROKE} />
      <path d="m5.8 9.2 1.5 1.5 3-3.1" {...STROKE} />
    </Svg>
  )
}

export function FolderMoveIcon(props: IconProps) {
  return (
    <Svg {...props}>
      <path d="M2 4.5A1.5 1.5 0 0 1 3.5 3h3l1.4 1.6H12.5A1.5 1.5 0 0 1 14 6.1v5.4a1.5 1.5 0 0 1-1.5 1.5h-9A1.5 1.5 0 0 1 2 11.5v-7Z" {...STROKE} />
      <path d="M5 8.8h5.6M8.6 6.8l2 2-2 2" {...STROKE} />
    </Svg>
  )
}

export function FolderEmptyIcon(props: IconProps) {
  return (
    <Svg {...props}>
      <path d="M2 4.5A1.5 1.5 0 0 1 3.5 3h3l1.4 1.6H12.5A1.5 1.5 0 0 1 14 6.1v5.4a1.5 1.5 0 0 1-1.5 1.5h-9A1.5 1.5 0 0 1 2 11.5v-7Z" {...STROKE} />
      <path d="m6.3 7.1 3.4 3.4M9.7 7.1l-3.4 3.4" {...STROKE} />
    </Svg>
  )
}

export function PersonIcon(props: IconProps) {
  return (
    <Svg {...props}>
      <circle cx="8" cy="5.5" r="2.8" {...STROKE} />
      <path d="M2.8 14c.6-2.7 2.6-4.2 5.2-4.2s4.6 1.5 5.2 4.2" {...STROKE} />
    </Svg>
  )
}

/** フォルダの一覧で、開いているか閉じているか */
export function ChevronIcon({ open }: { open: boolean }) {
  return (
    <svg width="16" height="16" viewBox="0 0 16 16" aria-hidden="true">
      <path
        d={open ? 'M4 6.5L8 10.5L12 6.5' : 'M6.5 4L10.5 8L6.5 12'}
        fill="none"
        stroke="currentColor"
        strokeWidth="1.6"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
    </svg>
  )
}

/** 鍵付きフォルダの、錠前の絵 */
export function LockIcon({ size = 18 }: { size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="none" aria-hidden="true">
      <rect x="4.5" y="10.5" width="15" height="10" rx="2.2" stroke="currentColor" strokeWidth="1.6" />
      <path
        d="M8 10.5V7.5a4 4 0 0 1 8 0v3M12 14.5v2.5"
        stroke="currentColor"
        strokeWidth="1.6"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
    </svg>
  )
}

/** フォルダの一覧の、フォルダの絵 */
export function FolderIcon({ open }: { open: boolean }) {
  return (
    <svg width="18" height="18" viewBox="0 0 16 16" aria-hidden="true">
      <path
        d={
          open
            ? 'M2 5A1.5 1.5 0 0 1 3.5 3.5H6L7.5 5.5h5A1.5 1.5 0 0 1 14 7l-.9 4.7a1.5 1.5 0 0 1-1.5 1.3H3.4a1.5 1.5 0 0 1-1.5-1.5V5Z'
            : 'M2 4.5A1.5 1.5 0 0 1 3.5 3H6l1.5 2H12.5A1.5 1.5 0 0 1 14 6.5V12a1.5 1.5 0 0 1-1.5 1.5h-9A1.5 1.5 0 0 1 2 12V4.5Z'
        }
        fill="currentColor"
      />
    </svg>
  )
}

export function BrandIcon({ size = 28 }: { size?: number }) {
  return (
    <img
      src="/icon.png"
      alt=""
      width={size}
      height={size}
      aria-hidden="true"
      className="brand-icon-img"
      style={{ width: size, height: size }}
    />
  )
}

