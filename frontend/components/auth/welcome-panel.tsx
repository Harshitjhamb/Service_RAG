import { PageStrip } from '@/components/page-strip'

const PAGES = { id: 'example', start: 88, end: 91 }

/** What the app does, beside the login form on large screens */
export function WelcomePanel() {
  return (
    <div className="dark hidden flex-1 flex-col justify-center bg-[#123d2e] [--card:158_50%_8%] [--input:156_22%_36%] px-12 py-16 text-white lg:flex xl:px-20">
      <div className="mx-auto w-full max-w-xl">
        <p className="flex items-center gap-2.5 font-semibold">
          <img src="/favicon.svg" alt="" className="h-8 w-8" />
          Service_RAG
        </p>
        <p className="mt-10 font-serif text-4xl font-semibold leading-tight tracking-tight 2xl:text-5xl 2xl:leading-tight">
          <span className="block">Ask a long PDF a question.</span>
          See the page it came from.
        </p>

        <figure className="mt-12 rounded-xl bg-black/20 p-6 ring-1 ring-white/15">
          <figcaption className="sr-only">An example of an answer</figcaption>
          <p className="font-serif text-xl font-semibold">Why are there two high tides a day?</p>
          <PageStrip pages={214} ranges={[PAGES]} isNew className="mt-4 text-white/80" />
          <p className="rise mt-4 font-serif leading-relaxed text-white/90 [animation-delay:500ms]">
            The Moon pulls hardest on the water facing it and least on the water on the far side. Both sides bulge, and
            the Earth turns through both bulges each day.
          </p>
          <p className="rise mt-5 flex items-baseline gap-2 text-sm [animation-delay:800ms]">
            Chapter 3. The Tidal Bulge
            <span className="leader" />
            <span className="tabular-nums text-white/80">pp. {PAGES.start}–{PAGES.end}</span>
          </p>
        </figure>
      </div>
    </div>
  )
}
