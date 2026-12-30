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
          <li key={job.id}>
            <Glyph name={job.glyph} />
            <b>{job.title}</b>
            <span className="dim">{running(Math.max(0, Math.floor((now - Date.parse(job.since)) / 60_000)))}{job.in_line && ', parts wait in line'}</span>
            <i aria-hidden="true" />
          </li>
        ))}
      </ul>
    </>
  )
}
