'use client'

import { useEffect, useState } from 'react'
import { PageStrip } from '@/components/page-strip'
import { cn } from '@/lib/utils'

const PAGES = 214
const SEARCH_MS = 700

const EXAMPLES = [
  {
    question: 'Why are there two high tides a day?',
    answer: 'The Moon pulls hardest on the water facing it and least on the water on the far side. Both sides bulge, and the Earth turns through both bulges each day.',
    chapter: 'Chapter 3. The Tidal Bulge',
    start: 88,
    end: 91,
  },
  {
    question: 'What makes a wave break?',
    answer: 'In shallow water the seabed slows the bottom of the wave while the top keeps going. The wave grows steeper until its crest falls forward.',
    chapter: 'Chapter 1. Waves on the Shore',
    start: 23,
    end: 25,
  },
  {
    question: 'Why is the sea salty?',
    answer: 'Rain slowly dissolves rock, and rivers carry its salts to the sea. The water leaves again as vapour, but the salt stays behind.',
    chapter: 'Chapter 6. What Rivers Bring',
    start: 167,
    end: 170,
  },
]

/** What the app does, for visitors to try */
export function ExampleAnswer() {
  const [shown, setShown] = useState(0)
  const [isSearching, setIsSearching] = useState(false)
  const { question, chapter, start, end } = EXAMPLES[shown]

  useEffect(() => {
    if (!isSearching) return
    const timer = setTimeout(() => setIsSearching(false), SEARCH_MS)
    return () => clearTimeout(timer)
  }, [isSearching, shown])

  const ask = (index: number) => {
    if (index === shown) return
    setShown(index)
    setIsSearching(true)
  }

  return (
    <>
      <figure className="rounded-xl bg-black/20 p-6 ring-1 ring-white/15">
        <figcaption className="sr-only">An example of an answer</figcaption>
        <p key={question} className="rise font-serif text-xl font-semibold">{question}</p>
        <PageStrip
          key={isSearching ? 'searching' : chapter}
          pages={PAGES}
          ranges={isSearching ? [] : [{ id: chapter, start, end }]}
          isSearching={isSearching}
          isNew
          className="mt-4 text-white/80"
        />
        {/* All answers take the same place, so the panel keeps its height */}
        <div className="mt-4 grid font-serif leading-relaxed text-white/90" aria-live="polite">
          {EXAMPLES.map(({ answer }, index) => {
            const isShown = index === shown && !isSearching
            return (
              <p key={`${index}-${isShown}`} className={cn('col-start-1 row-start-1', !isShown && 'invisible')}>
                {isShown ? <Written text={answer} /> : answer}
              </p>
            )
          })}
        </div>
        <p
          key={`${chapter}-${isSearching}`}
          className={cn('mt-5 flex items-baseline gap-2 text-sm', isSearching ? 'invisible' : 'rise [animation-delay:800ms]')}
        >
          {chapter}
          <span className="leader" />
          <span className="tabular-nums text-white/80">pp. {start}–{end}</span>
        </p>
      </figure>

      <div role="group" aria-label="Example questions" className="mt-4 flex flex-wrap gap-2">
        {EXAMPLES.map(({ question }, index) => (
          <button
            key={question}
            type="button"
            aria-pressed={index === shown}
            onClick={() => ask(index)}
            className="rounded-full px-3.5 py-1.5 text-sm text-white/85 ring-1 ring-white/25 transition hover:-translate-y-0.5 hover:bg-white/10 hover:text-white focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-white active:translate-y-0 aria-pressed:bg-white aria-pressed:text-[#123d2e]"
          >
            {question}
          </button>
        ))}
      </div>
    </>
  )
}

/** A text that appears word by word, as in a real answer */
function Written({ text }: { text: string }) {
  return (
    <>
      {text.split(' ').map((word, index) => (
        <span key={index} className="ink" style={{ animationDelay: `${150 + index * 22}ms` }}>{word} </span>
      ))}
    </>
  )
}
