/** A warm, arch-inspired campus illustration for The Hashemite University. */
export function Campus() {
  return (
    <svg viewBox="0 0 700 216" className="campus" aria-hidden="true">
      <defs>
        <pattern id="arcade" width="56" height="105" patternUnits="userSpaceOnUse">
          <path fill="#92ded0" d="M0 0H56V105H47V35a19 19 0 0 0-38 0v70H0Z" />
          <path fill="#3faeae" d="M9 105V35a19 19 0 0 1 28-17Q16 17 16 39v66Z" />
        </pattern>
        <g id="cypress">
          <path fill="#143e56" d="M-2 0v-20h4V0Z" />
          <path fill="#32ae9e" d="M0-112Q-32-12 0-12Q32-12 0-112" />
          <path fill="#147873" d="M0-112V-12Q32-12 0-112" />
        </g>
      </defs>
      <circle cx="508" cy="98" r="76" fill="#ffd681" />
      <path fill="#366ac5" d="M0 135 116 81l107 37 92-29 194 42 191-65v150H0Z" />
      <path fill="#234995" d="m0 109 180 41 133-36 270 39 117-48v111H0Z" />
      <path fill="#102d56" d="M0 105h700v111H0Z" />
      <path fill="url(#arcade)" d="M0 105h700v105H0Z" />
      <path fill="#d0f5ea" d="M0 100h700v6H0Z" />
      <path fill="#236663" d="M274 56h152l15 14v140H274Z" />
      <path fill="#d0f5ea" d="M274 56h152v154H274Z" />
      <path fill="#83cabc" d="M290 210V116q0-31 60-49 60 18 60 49v94Z" />
      <path fill="#122f57" d="M302 210v-90q0-25 48-41 48 16 48 41v90Z" />
      <path fill="#3277ba" d="M316 210v-80q0-21 34-33 34 12 34 33v80Z" />
      <path fill="#86d8cb" d="M316 166h68v44h-68Z" />
      <path fill="#e6fbf3" d="M263 50h174v8H263Z" />
      <path stroke="#cdeafa" strokeWidth="3" fill="none" d="M114 42q12 0 17 8 6-11 19-11m30 25q8-2 13 5 4-8 13-8" />
      {[26, 82, 242, 466, 596, 648].map((x, i) => (
        <use key={x} href="#cypress" transform={`translate(${x} 215) scale(${[1.42, .88, 1.12, .78, 1.23, 1.65][i]})`} />
      ))}
      <path fill="#e6fbf3" d="M0 210h700v6H0Z" />
    </svg>
  );
}
