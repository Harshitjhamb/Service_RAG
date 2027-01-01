export interface Welcome {
  greeting: string
  text: string
}

interface WelcomePanelProps extends Welcome {
  name: string // added to the greeting while it is typed
  children: React.ReactNode
}

/** Beside the form on large screens. What it shows leans a little towards the mouse. */
export function WelcomePanel({ greeting, text, name, children }: WelcomePanelProps) {
  const lean = ({ currentTarget, clientX, clientY }: React.PointerEvent<HTMLDivElement>) => {
    const { left, top, width, height } = currentTarget.getBoundingClientRect()
    currentTarget.style.setProperty('--lean-x', String((clientX - left) / width - 0.5))
    currentTarget.style.setProperty('--lean-y', String((clientY - top) / height - 0.5))
  }
  const standStraight = ({ currentTarget }: React.PointerEvent<HTMLDivElement>) => {
    currentTarget.style.setProperty('--lean-x', '0')
    currentTarget.style.setProperty('--lean-y', '0')
  }

  return (
    <div
      onPointerMove={lean}
      onPointerLeave={standStraight}
      className="dark sticky top-0 hidden h-dvh flex-1 flex-col justify-center overflow-hidden bg-[#123d2e] [--card:158_50%_8%] [--input:156_22%_36%] px-12 py-8 text-white lg:flex xl:px-20"
    >
      <div className="mx-auto w-full max-w-xl">
        <p className="flex items-center gap-2.5 font-semibold">
          <img src="/favicon.svg" alt="" className="h-8 w-8" />
          Service_RAG
        </p>
        <div className="mt-[clamp(1rem,4vh,2.5rem)] font-serif">
          <p className="rise truncate pb-1.5 text-5xl font-semibold leading-tight tracking-tight 2xl:text-6xl 2xl:leading-tight">
            {greeting}
            {name && <span className="ink">, </span>}
            {Array.from(name).map((letter, place) => <span key={place} className="ink whitespace-pre">{letter}</span>)}
          </p>
          <p className="rise text-2xl text-white/80 [animation-delay:150ms]">{text}</p>
        </div>
        <div className="leaning mt-[clamp(1.25rem,5vh,3rem)]">{children}</div>
      </div>
    </div>
  )
}
