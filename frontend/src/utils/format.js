export const DEFAULT_ZONE = 'Asia/Kolkata'

export function niceLabel(text) {
  return String(text || '').replaceAll('_', ' ').replace(/^\w/, letter => letter.toUpperCase())
}

export function localDate(value = new Date(), timeZone = DEFAULT_ZONE) {
  const values = Object.fromEntries(new Intl.DateTimeFormat('en-CA', {
    year: 'numeric', month: '2-digit', day: '2-digit', timeZone,
  }).formatToParts(new Date(value)).map(part => [part.type, part.value]))
  return [values.year, values.month, values.day].join('-')
}

export function displayTime(value, timeZone = DEFAULT_ZONE) {
  return new Intl.DateTimeFormat('en-IN', {
    hour: 'numeric', minute: '2-digit', timeZone,
  }).format(new Date(value))
}

export function displayDate(value, timeZone = DEFAULT_ZONE) {
  return new Intl.DateTimeFormat('en-IN', {
    day: 'numeric', month: 'short', year: 'numeric', timeZone,
  }).format(new Date(value))
}

export function money(value, currency) {
  try {
    return new Intl.NumberFormat('en-IN', { style: 'currency', currency, maximumFractionDigits: 0 }).format(value)
  } catch {
    return String(value) + ' ' + currency
  }
}

export function interval(value) {
  if (value == null) return '—'
  return value >= 1000 ? (value / 1000).toFixed(2) + ' s' : value + ' ms'
}

export function instantForDate(date, wallTime, timezone) {
  const target = Date.parse(date + 'T' + wallTime + ':00Z')
  let guess = target
  const formatter = new Intl.DateTimeFormat('en-CA', {
    year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit',
    hourCycle: 'h23', timeZone: timezone,
  })
  for (let i = 0; i < 3; i++) {
    const value = Object.fromEntries(formatter.formatToParts(new Date(guess)).map(part => [part.type, part.value]))
    const shown = Date.parse([value.year, value.month, value.day].join('-') + 'T' + value.hour + ':' + value.minute + ':00Z')
    if (target === shown) return new Date(guess).toISOString()
    guess += target - shown
  }
  throw new Error('That local time is unavailable in the clinic timezone.')
}
