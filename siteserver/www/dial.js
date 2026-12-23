const ROUND = 12000
const STEPS = 5
const dial = document.querySelector('.dial')
const wedge = dial.querySelector('[data-wedge]')
const hand = dial.querySelector('[data-hand]')
const numbers = dial.querySelectorAll('[data-number]')
const steps = [...dial.querySelector('[data-steps]').children]
const still = matchMedia('(prefers-reduced-motion: reduce)')

const at = (turn, rx, ry = rx) => [Math.sin(turn * 2 * Math.PI) * rx, -Math.cos(turn * 2 * Math.PI) * ry].map((n) => n.toFixed(2))

function turnTo(turn) {
  const [x, y] = at(turn, 100)
  wedge.setAttribute('d', `M0 0V-100A100 100 0 ${turn > 0.5 ? 1 : 0} 1 ${x} ${y}Z`)
  const [hx, hy] = at(turn, 116)
  hand.setAttribute('x2', hx)
  hand.setAttribute('y2', hy)
  steps.forEach((step, i) => step.classList.toggle('is-now', Math.floor(turn * STEPS) === i))
}

steps.forEach((step, i) => {
  const [x, y] = at((i + 0.5) / STEPS, 124, 118)
  step.setAttribute('x', x)
  step.setAttribute('y', y)
})

function tick(now) {
  if (still.matches) return
  turnTo((now % ROUND) / ROUND)
  requestAnimationFrame(tick)
}
const start = () => (still.matches ? turnTo(0.8) : requestAnimationFrame(tick))
still.addEventListener('change', start)
start()

function show(code, hue) {
  document.body.style.setProperty('--h', hue)
  for (const number of numbers) number.textContent = code
}
for (const door of document.querySelectorAll('.door')) {
  const open = () => show(door.dataset.code, door.style.getPropertyValue('--h'))
  const close = () => show('200', 72)
  door.addEventListener('pointerenter', open)
  door.addEventListener('focus', open)
  door.addEventListener('pointerleave', close)
  door.addEventListener('blur', close)
}
