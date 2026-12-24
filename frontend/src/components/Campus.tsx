export function Campus() {
  return (
    <svg aria-hidden="true" viewBox="0 0 760 390" className="campus">
      <defs>
        <pattern
          id="arches"
          width="64"
          height="150"
          patternUnits="userSpaceOnUse"
          y="211"
        >
          <rect width="64" height="150" fill="#f8dca8" />
          <path fill="#b46d53" d="M8 150V49Q8 29 32 16Q56 29 56 49V150" />
          <path fill="#573850" d="M16 150V52Q16 32 36 21Q56 35 56 50V150" />
          <path stroke="#ecbb86" strokeWidth="3" d="M0 8H64M0 57H11M54 57H64" />
        </pattern>
        <g id="tree">
          <path fill="#173d44" d="M0 0Q-42 0 0-180Q42 0 0 0" />
          <path fill="#276458" d="M0 0Q-42 0 0-180Z" />
        </g>
      </defs>
      <circle cx="548" cy="147" r="108" fill="#ffcb72" />
      <path fill="#d9a08b" d="M0 189 146 126 399 211 621 147 760 115V390H0Z" />
      <path fill="#ad6061" d="m0 144 229 73 241-41 290 68v146H0Z" />
      <path fill="#eec190" d="M0 198h760v154H0z" />
      <path fill="url(#arches)" d="M0 211h760v141H0z" />
      <path fill="#87454d" d="M264 144h232l27 26v182H264Z" />
      <path fill="#f8dca8" d="M264 144h232v208H264Z" />
      <path fill="#d69268" d="M284 352V237q0-42 96-80 96 38 96 80v115" />
      <path fill="#173044" d="M299 352V240q0-35 81-69 81 34 81 69v112" />
      <path fill="#ac6260" d="M319 352V251q0-27 61-53 61 26 61 53v101" />
      <path fill="#ffd691" d="M333 352V259q0-24 47-46 47 22 47 46v93" />
      <path fill="#bd725a" d="M333 321l46-28 48 17v42h-94Z" />
      <path stroke="#faf0cc" strokeWidth="10" d="M252 142h256M0 354h760" />
      <path
        stroke="#86404a"
        strokeWidth="3"
        fill="none"
        d="M382 137V30M108 68q14-2 23 9 8-13 22-12m17 32q10-3 17 6 5-9 18-9"
      />
      <path fill="#881b37" d="M382 32q-42-10-88 12v41q46-21 88-12Z" />
      {[18, 84, 222, 541, 611, 720].map((x, i) => (
        <use
          key={x}
          href="#tree"
          transform={`translate(${x} 366) scale(${[1.5, 1, 0.78, 0.7, 1.27, 1.7][i]})`}
        />
      ))}
      <path fill="#173d44" d="M0 344q128-44 333 13h94q235-52 333-22v55H0Z" />
      <path fill="#f2bb87" d="M333 357h94l72 33H261Z" />
    </svg>
  );
}
