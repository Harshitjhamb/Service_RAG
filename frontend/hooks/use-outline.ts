import { useCallback, useEffect, useState } from 'react'
import { treeApi, type Section } from '@/lib/api'

export interface Outline {
  sections: Section[] | null // null until loaded
  error: string
  reload: () => void
}

/** The table of contents of a document. Give it null for no document. */
export function useOutline(documentId: number | null): Outline {
  const [loaded, setLoaded] = useState<{ documentId: number; sections: Section[] } | null>(null)
  const [error, setError] = useState('')
  const [attempt, setAttempt] = useState(0)

  useEffect(() => {
    if (documentId === null) return
    let isCurrent = true
    setError('')
    treeApi.getOutline(documentId)
      .then((sections) => isCurrent && setLoaded({ documentId, sections }))
      .catch((e) => isCurrent && setError(e.message))
    return () => {
      isCurrent = false
    }
  }, [documentId, attempt])

  const reload = useCallback(() => setAttempt((count) => count + 1), [])
  return { sections: loaded?.documentId === documentId ? loaded.sections : null, error, reload }
}

/** The innermost section that a page is in. A page where one ends and the next begins counts for the later one. */
export function sectionAt(sections: Section[], page: number): Section | undefined {
  const around = sections.filter(({ start, end }) => start <= page && page <= end).pop()
  return around && (sectionAt(around.sections, page) ?? around)
}

/** The section with this ID, after all the sections it is inside of. Empty if there is none. */
export function findSection(sections: Section[], id: string): Section[] {
  for (const section of sections) {
    if (section.id === id) return [section]
    const inside = findSection(section.sections, id)
    if (inside.length > 0) return [section, ...inside]
  }
  return []
}
