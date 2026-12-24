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
          <rect width="64" height="150" fill="#FFFFFF" />
          <path fill="#989898" d="M8 150V49Q8 29 32 16Q56 29 56 49V150" />
          <path fill="#3D3D3D" d="M16 150V52Q16 32 36 21Q56 35 56 50V150" />
          <path stroke="#E1E1E1" strokeWidth="3" d="M0 8H64M0 57H11M54 57H64" />
        </pattern>
        <g id="tree">
          <path fill="#222222" d="M0 0Q-42 0 0-180Q42 0 0 0" />
          <path fill="#515151" d="M0 0Q-42 0 0-180Z" />
        </g>
      </defs>
      <circle cx="548" cy="147" r="132" fill="var(--accent-halo)" />
      <circle cx="548" cy="147" r="108" fill="#DC6745" />
      <path fill="#CCCCCC" d="M0 189 146 126 399 211 621 147 760 115V390H0Z" />
      <path fill="#B4B4B4" d="m0 144 229 73 241-41 290 68v146H0Z" />
      <path fill="#EEEEEE" d="M0 198h760v154H0z" />
      <path fill="url(#arches)" d="M0 211h760v141H0z" />
      <path fill="#929292" d="M264 144h232l27 26v182H264Z" />
      <path fill="#FFFFFF" d="M264 144h232v208H264Z" />
      <path fill="#E1E1E1" d="M284 352V237q0-42 96-80 96 38 96 80v115" />
      <path fill="#222222" d="M299 352V240q0-35 81-69 81 34 81 69v112" />
      <path fill="#737373" d="M319 352V251q0-27 61-53 61 26 61 53v101" />
      <path fill="#F3F3F3" d="M333 352V259q0-24 47-46 47 22 47 46v93" />
      <path fill="#C7C7C7" d="M333 321l46-28 48 17v42h-94Z" />
      <path stroke="#FFFFFF" strokeWidth="10" d="M252 142h256M0 354h760" />
      <path
        stroke="#3D3D3D"
        strokeWidth="3"
        fill="none"
        d="M382 137V30M108 68q14-2 23 9 8-13 22-12m17 32q10-3 17 6 5-9 18-9"
      />
      <path fill="#DC6745" d="M382 32q-42-10-88 12v41q46-21 88-12Z" />
      {[18, 84, 222, 541, 611, 720].map((x, i) => (
        <use
          key={x}
          href="#tree"
          transform={`translate(${x} 366) scale(${[1.5, 1, 0.78, 0.7, 1.27, 1.7][i]})`}
        />
      ))}
      <path fill="#222222" d="M0 344q128-44 333 13h94q235-52 333-22v55H0Z" />
      <path fill="#E7E7E7" d="M333 357h94l72 33H261Z" />
    </svg>
  );
}
