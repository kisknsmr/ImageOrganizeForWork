type PagerProps = {
  page: number
  totalPages: number
  onChange: (page: number) => void
  disabled?: boolean
}

/** ページ送り（‹ 1 / 24 ›） */
export function Pager({ page, totalPages, onChange, disabled = false }: PagerProps) {
  return (
    <div className="pager" role="group" aria-label="ページ送り">
      <button
        type="button"
        className="icon-button"
        disabled={disabled || page <= 1}
        onClick={() => onChange(page - 1)}
        title="前のページ"
        aria-label="前のページ"
      >
        ‹
      </button>
      <span className="pager-label">
        {page.toLocaleString()} / {totalPages.toLocaleString()}
      </span>
      <button
        type="button"
        className="icon-button"
        disabled={disabled || page >= totalPages}
        onClick={() => onChange(page + 1)}
        title="次のページ"
        aria-label="次のページ"
      >
        ›
      </button>
    </div>
  )
}
