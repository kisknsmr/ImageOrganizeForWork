import { useState } from 'react'
import { api } from '../../api/client'
import { Spinner } from '../../components/Spinner'
import type { PersonSummary } from '../../types'
import { PeopleDialog } from './PeopleDialog'
import type { PeopleVM } from './usePeople'

const photoTotal = (person: PersonSummary) => person.photo_count + person.foldered_file_ids.length

/** 選んだ人たちを、どの人にまとめるかを決める窓。名前を付けてある人なら、選んでいなくてもまとめ先にできる */
export function MergeDialog({ vm, onClose }: { vm: PeopleVM; onClose: () => void }) {
  const { people, checkedPeople, mergeMutation } = vm
  const picked = [...checkedPeople].sort(
    (a, b) => Number(b.is_named) - Number(a.is_named) || photoTotal(b) - photoTotal(a),
  )
  const others = people.filter((p) => p.is_named && !p.ignored && !checkedPeople.includes(p))
  const [targetId, setTargetId] = useState<number | null>(
    picked.length > 1 ? picked[0].id : (others[0]?.id ?? null),
  )
  const target = people.find((p) => p.id === targetId)
  const sources = picked.filter((p) => p.id !== targetId)
  const ready = target !== undefined && sources.length > 0

  const option = (person: PersonSummary) => (
    <label key={person.id} className={`merge-option ${person.id === targetId ? 'on' : ''}`}>
      <input
        type="radio"
        name="merge-target"
        checked={person.id === targetId}
        onChange={() => setTargetId(person.id)}
      />
      {person.representative_face_id != null ? (
        <img src={api.faceAvatarUrl(person.representative_face_id, 192)} alt="" loading="lazy" />
      ) : (
        <span className="person-avatar-fallback">?</span>
      )}
      <span className="merge-option-text">
        <b>{person.name}</b>
        <small className="muted">
          {photoTotal(person).toLocaleString()} 枚{person.has_folder ? '・フォルダあり' : ''}
        </small>
      </span>
    </label>
  )

  return (
    <PeopleDialog title="同じ人としてまとめる" onClose={onClose}>
      <h4 className="merge-heading">どの人にまとめますか？</h4>
      <div className="merge-options">{picked.map(option)}</div>
      {others.length > 0 && (
        <>
          <h4 className="merge-heading">名前を付けてある、ほかの人にまとめる</h4>
          <div className="merge-options">{others.map(option)}</div>
        </>
      )}
      <div className="merge-foot">
        <p className="muted">
          {ready
            ? `「${sources.map((p) => p.name).join('」「')}」を「${target.name}」にまとめます。`
            : 'まとめ先を選んでください。'}
          {ready && sources.some((p) => p.has_folder) && '作ってある人物フォルダの中身も、まとめ先へ移します。'}
          {ready && 'あとから「統合の履歴」で元に戻せます。'}
        </p>
        <button
          type="button"
          className="button"
          disabled={!ready || mergeMutation.isPending}
          onClick={() =>
            mergeMutation.mutate(
              { targetId: target!.id, sourceIds: sources.map((p) => p.id) },
              { onSuccess: onClose },
            )
          }
        >
          {mergeMutation.isPending ? <Spinner size={14} inline /> : null}
          この人にまとめる
        </button>
      </div>
    </PeopleDialog>
  )
}
