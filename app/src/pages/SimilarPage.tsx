import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { api } from '../api/client'
import { AnalysisNotice } from '../components/AnalysisNotice'
import { GroupCleaner } from '../components/group-cleaner/GroupCleaner'
import { QueryState } from '../components/QueryState'
import { TruncationNotice } from '../components/TruncationNotice'
import { useSimilarGroups } from '../hooks/useCleanupQueries'
import type { FileItem } from '../types'
import { formatDate, formatFileSize } from '../utils/format'

/** 画像の大きさ（縦横の画素数）とファイルサイズ。大きさは右のプレビューと同じ情報を使う */
function PhotoSize({ item }: { item: FileItem }) {
  const { data } = useQuery({ queryKey: ['file-info', item.id], queryFn: () => api.fileInfo(item.id) })
  const pixels = data?.width && data.height ? `${data.width.toLocaleString()} × ${data.height.toLocaleString()} · ` : ''
  return <>{pixels + formatFileSize(data?.size ?? item.size)}</>
}

export function SimilarPage() {
  // null = 未編集。既定値はサーバー設定に追従させる
  const [distanceInput, setDistanceInput] = useState<number | null>(null)
  const settings = useQuery({ queryKey: ['settings'], queryFn: api.settings })
  // 上限はサーバー側の config.MAX_SIMILARITY_DISTANCE に合わせる。
  // ハードコードしていると config を下げたときに 422 になる。
  const maxDistance = settings.data?.defaults.max_similarity_distance ?? 25
  const distance = distanceInput ?? settings.data?.defaults.similarity_threshold ?? 5
  const similar = useSimilarGroups(distance, settings.isSuccess)

  return (
    <section className="page wide cleaner-page">
      <header className="page-header">
        <h2>類似写真</h2>
        <p className="page-subtitle">似た写真を 1 組ずつ見て、残す写真を選びます。捨てた写真は「元に戻す」で戻せます。</p>
      </header>
      <AnalysisNotice />
      <TruncationNotice
        info={similar.data}
        shown={similar.data?.scanned ?? 0}
        subject="解析済みの写真"
        hint="全部を比べるには、先にいらない写真を片付けてください。"
      />
      <QueryState
        isLoading={similar.isPending}
        isError={similar.isError}
        error={similar.error}
        isEmpty={false}
        loadingMessage="全部の写真を見比べています。数秒かかります..."
      />
      {similar.isSuccess && (
        <GroupCleaner
          name="similar"
          queryKey={['similar', distance]}
          groups={similar.data.groups}
          emptyMessage="似た写真は見つかりませんでした。"
          groupMeta={(group) => formatDate(group.items[0]?.mtime ?? 0)}
          itemMeta={(item) => (
            <>
              くっきり度 {typeof item.blur_score === 'number' ? Math.round(item.blur_score) : '-'} ·{' '}
              {formatDate(item.mtime)}
              <br />
              <PhotoSize item={item} />
            </>
          )}
          controls={
            <label className="field-inline" title="数字が小さいほど、そっくりな写真だけを同じ組にします">
              似ている幅
              <input
                className="input"
                type="number"
                min={0}
                max={maxDistance}
                value={distance}
                onChange={(e) =>
                  setDistanceInput(Math.min(maxDistance, Math.max(0, Number(e.target.value) || 0)))
                }
              />
            </label>
          }
        />
      )}
    </section>
  )
}
