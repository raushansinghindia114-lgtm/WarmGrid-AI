import { ArrowDown, Building2, HandHeart, Info, MapPin, Snowflake } from 'lucide-react'
import ApiStatus from './ApiStatus'

const roles = [
  {
    title: 'Citizens',
    icon: MapPin,
    colors: 'bg-[#fff0e6] text-[#d9531e]',
    description: 'Flag someone who may need warmth, shelter, or a check-in during a cold wave.',
  },
  {
    title: 'Volunteers',
    icon: HandHeart,
    colors: 'bg-[#e3f5f3] text-[#147c75]',
    description: 'Respond to approved requests and keep shelter teams updated as help arrives.',
  },
  {
    title: 'NGO administrators',
    icon: Building2,
    colors: 'bg-[#e9eefe] text-[#4761b2]',
    description: 'Track shelter capacity, review resource needs, and approve assistance assignments.',
  },
]

function Brand() {
  return (
    <a href="#overview" className="flex items-center gap-2 text-xl font-extrabold tracking-tight sm:text-2xl">
      <img src="/warmgrid.svg" width="36" height="36" alt="" />
      <span>WarmGrid <span className="text-ember">AI</span></span>
    </a>
  )
}

export default function App() {
  return (
    <div id="overview">
      <header className="border-b border-slate-200/80 bg-white">
        <div className="wrap flex min-h-18 flex-wrap items-center justify-between gap-2 py-3 md:min-h-20">
          <Brand />
          <nav aria-label="Main" className="hidden items-center gap-9 text-sm font-bold md:flex">
            <a href="#overview">Overview</a>
            <a href="#roles">Community roles</a>
            <a href="#how">How it works</a>
          </nav>
          <ApiStatus />
        </div>
      </header>

      <main>
        <section aria-labelledby="headline" className="hero">
          <div className="wrap relative z-10 py-11 md:py-16 lg:py-20">
            <p className="flex items-center gap-2 text-xs font-extrabold tracking-[.15em] text-[#35658b] uppercase">
              <Snowflake size={19} aria-hidden="true" /> Cold wave response
            </p>
            <h1 id="headline" className="mt-5 font-extrabold tracking-[-.055em]">
              Warmth when it<br /><span className="text-ember">matters most.</span>
            </h1>
            <p className="mt-5 max-w-[29rem] text-base leading-relaxed font-medium text-slate-600 md:w-[45%] lg:text-lg">
              WarmGrid AI brings citizens, volunteers, and shelters together to coordinate help during cold waves.
            </p>
            <a href="#roles" className="mt-7 inline-flex items-center gap-4 rounded-xl bg-[#ca4212] px-6 py-3.5 font-extrabold text-white shadow-md shadow-orange-900/10 transition-colors hover:bg-[#ad370e]">
              Explore roles <ArrowDown size={18} aria-hidden="true" />
            </a>
            <p className="mt-5 flex items-center gap-2 text-xs font-semibold text-slate-600 sm:text-sm">
              <Info size={15} aria-hidden="true" /> Prototype only. No live assistance requests.
            </p>
          </div>
          <img className="winter" src="/winter.svg" alt="" />
        </section>

        <section id="roles" aria-labelledby="roles-heading" className="wrap py-12 md:py-16">
          <h2 id="roles-heading">A role for everyone</h2>
          <div className="mt-8 grid gap-5 md:grid-cols-3">
            {roles.map(({ title, icon: Icon, colors, description }) => (
              <article key={title} className="rounded-2xl border border-slate-200 bg-white p-6 shadow-[0_4px_18px_#263b5b08] lg:p-7">
                <div className={`mb-5 grid size-13 place-items-center rounded-2xl ${colors}`}>
                  <Icon size={27} strokeWidth={2} aria-hidden="true" />
                </div>
                <h3 className="text-xl font-extrabold tracking-tight">{title}</h3>
                <p className="mt-2 leading-relaxed text-slate-600">{description}</p>
              </article>
            ))}
          </div>
        </section>

        <section id="how" aria-labelledby="how-heading" className="border-y border-slate-200 bg-[#f4f9ff] py-14">
          <div className="wrap">
            <h2 id="how-heading">How it works</h2>
            <p className="mx-auto mt-5 max-w-2xl text-center leading-7 text-slate-600">
              In the planned workflow, a citizen reports a need. An NGO administrator reviews
              available shelter resources and approves an assignment before a volunteer responds.
              AI can help summarize reports. It cannot assign people or reserve beds.
            </p>
          </div>
        </section>
      </main>
      <footer className="wrap flex flex-wrap items-center justify-between gap-5 py-8">
        <Brand />
        <a className="text-sm font-bold" href="#overview">Back to top ↑</a>
      </footer>
    </div>
  )
}
