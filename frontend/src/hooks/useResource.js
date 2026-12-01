import { useCallback, useEffect, useState } from 'react'

export function useResource(load) {
  const [version, setVersion] = useState(0)
  const [state, setState] = useState({ data: null, error: '', loading: true })
  const reload = useCallback(() => setVersion(v => v + 1), [])
  useEffect(() => {
    const controller = new AbortController()
    setState(current => ({ ...current, error: '', loading: true }))
    load(controller.signal).then(data => {
      if (!controller.signal.aborted) setState({ data, error: '', loading: false })
    }).catch(error => {
      if (!controller.signal.aborted) {
        setState(current => ({ ...current, error: error.message || 'Could not load this page.', loading: false }))
      }
    })
    return () => controller.abort()
  }, [load, version])
  return { ...state, reload }
}
