import { useLive } from '../api/client'
import { Glyph, type GlyphName } from './Glyph'
import { useNow } from './RightNow'

interface Job { id: number; glyph: GlyphName; title: string; since: string; in_line: boolean }

const running = (minutes: number) => (minutes < 60 ? `${minutes} min` : `${Math.floor(minutes / 60)} h ${minutes % 60} min`)

/** Every job that runs right now on GitHub's free computers. Hidden when there is none. */
export function WorkingNow() {
  const jobs = useLive<Job[]>('work', 120).data ?? []
  const now = useNow()
  if (!jobs.length) return null
  return (
    <>
      <h2>Working right now</h2>
      <ul className="working">
        {jobs.map((job) => (
          <li key={job.id} className={job.in_line ? 'waiting' : undefined}>
            <Glyph name={job.glyph} />
            <b>{job.title}</b>
            <span className="dim">{job.in_line ? 'Waits for a free computer' : running(Math.max(0, Math.floor((now - Date.parse(job.since)) / 60_000)))}</span>
            {!job.in_line && <i aria-hidden="true" />}
          </li>
        ))}
      </ul>
    </>
  )
}
