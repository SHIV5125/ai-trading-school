import { useSyncExternalStore } from 'react'

const phone = matchMedia('(max-width: 600px)')
const onTurn = (change: () => void) => {
  phone.addEventListener('change', change)
  return () => phone.removeEventListener('change', change)
}
/** True on a narrow screen, where a picture needs another shape and not only another size. */
export const usePhone = () => useSyncExternalStore(onTurn, () => phone.matches)
