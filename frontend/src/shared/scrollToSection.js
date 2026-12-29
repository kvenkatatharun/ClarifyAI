export function scrollToSection(sectionId, reducedMotion = false) {
  const target = document.getElementById(sectionId)
  if (!target) return
  target.scrollIntoView({
    behavior: reducedMotion ? 'auto' : 'smooth',
    block: 'start',
  })
}
