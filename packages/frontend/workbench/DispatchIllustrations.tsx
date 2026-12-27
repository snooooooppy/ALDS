// A refrigerated depot, a short route and the delivery vehicle share one horizon.
export function DispatchScene({ showCargo = true }: { showCargo?: boolean }) {
  return (
    <svg
      className="prep-scene"
      viewBox="0 0 484 136"
      fill="none"
      aria-hidden="true"
      strokeLinecap="round"
      strokeLinejoin="round"
    >
      <defs>
        <linearGradient id="depot-sky" x2="0" y2="1">
          <stop stopColor="#c3e3fb" />
          <stop offset="1" stopColor="#ddecfb" stopOpacity=".24" />
        </linearGradient>
        <linearGradient id="depot-ground">
          <stop stopColor="#579bd3" stopOpacity="0" />
          <stop offset=".36" stopColor="#579bd3" />
          <stop offset=".86" stopColor="#579bd3" />
          <stop offset="1" stopColor="#579bd3" stopOpacity="0" />
        </linearGradient>
        <g id="depot-wheel" stroke="#256294" strokeWidth="4">
          <circle r="6" fill="#effaff" />
          <circle r="1" strokeWidth="1" fill="#256294" />
        </g>
        <g id="depot-door">
          <path d="M0 0h26v30H0z" fill="#a6cef0" stroke="#71a9d8" />
          <path d="M3 5h20m-20 5h20m-20 5h20m-20 5h20m-20 5h20" stroke="#e7f5ff" />
        </g>
        <g id="depot-tree">
          <path d="M0 0c-17 0-5-32 0-32S17 0 0 0" fill="#b4dafa" />
          <path d="M0-18V7m-4-21 4 5 5-4" stroke="#689fd1" />
        </g>
        <g id="depot-cold" stroke="currentColor" strokeWidth="1.55">
          {[0, 60, 120, 180, 240, 300].map((angle) => (
            <path key={angle} transform={`rotate(${angle})`} d="M0 0v-9m-3 1 3 3 3-3" />
          ))}
        </g>
      </defs>
      <path
        d="M29 114V87h15v-9h21v15h17V74h15V58h25v56h14V45h17v14h11v55h24V26h27v88h12V48h15v12h13v54h39V83h13V52h22v62h32V74h16v40h11V60h19v54h9V80h14v34h11V96h16v18Z"
        fill="url(#depot-sky)"
        opacity=".67"
      />
      <path
        d="M357 27h50c-5-6-12-6-16-5a12 12 0 0 0-22 0c-4 0-9 1-12 5ZM97 46h38a9 9 0 0 0-10-4c-4-9-14-10-19 0a11 11 0 0 0-9 4Z"
        fill="#fff"
      />
      <path d="M20 115H475" stroke="url(#depot-ground)" strokeWidth="1.5" />
      <path d="M90 121h129m36 3h52m45-4h63" stroke="#aecfeb" strokeWidth="1.5" />
      <use href="#depot-tree" x="79" y="107" />
      <use href="#depot-tree" x="412" y="107" />
      <use href="#depot-tree" transform="translate(431 109) scale(.72)" />
      <g stroke="#74abdb" strokeWidth="1.5">
        <path d="M113 115V63l54-24 53 24v52" fill="#f9fdff" />
        <path d="M220 63h63v52h-63" fill="#d7ecff" />
        <path d="m107 62 60-27 53 24h67v6h-68l-52-24-60 27Z" fill="#96c7ee" />
        <path d="M112 77h169M119 109h89" stroke="#c0dcf5" />
        <path d="M227 71h47m-47 6h47" stroke="#88b9e6" strokeWidth="3" />
      </g>
      <use href="#depot-door" x="127" y="84" />
      <use href="#depot-door" x="175" y="84" />
      <use href="#depot-cold" color="#1686cb" x="166" y="61" />
      <path d="M198 38Q271-8 345 39" stroke="#81b9e3" strokeWidth="1.5" strokeDasharray="4 6" />
      <circle cx="271" cy="15" r="4" fill="white" stroke="#479bd5" strokeWidth="2" />
      <path d="M369 64c-3-5-14-14-14-23a14 14 0 1 1 28 0c0 9-11 18-14 23" fill="#419ee2" />
      <circle cx="369" cy="41" r="5.5" fill="#fafdff" />
      <g className="depot-truck">
        <g stroke="#388cca" strokeWidth="1.6">
          <rect x="251" y="60" width="84" height="45" rx="3" fill="#fff" />
          <path d="M335 73h24l15 19v14h-39Z" fill="#68baf3" />
          <path d="M343 78h13l10 12h-23Z" fill="#f3fbff" />
          <path d="M343 95h5m-92 3h74" />
          <path d="M246 103h132v5H246Z" fill="#75afe3" />
          <path d="M335 66h9v7h-9" fill="#ecf8ff" />
        </g>
        <use href="#depot-cold" x="294" y="81" color="#2098da" />
        <use href="#depot-wheel" x="270" y="107" />
        <use href="#depot-wheel" x="356" y="107" />
      </g>
      {showCargo && (
        <g stroke="#569bd3" strokeWidth="1.25">
          <rect x="186" y="111" width="57" height="5" rx="1" fill="#8abfea" />
          {[187, 215, 201].map((x, i) => (
            <g key={x} transform={`translate(${x} ${i === 2 ? 71 : 91})`}>
              <rect width="26" height="20" rx="1" fill="#fff" />
              <path d="M10 0h6v7h-6z" fill="#b8d9f5" />
              <path d="M4 16h5" />
            </g>
          ))}
        </g>
      )}
    </svg>
  );
}

export function OrderSheet({ loaded }: { loaded: boolean }) {
  return (
    <svg
      className="prep-sheet"
      viewBox="0 0 104 80"
      fill="none"
      aria-hidden="true"
      strokeWidth="1.6"
      strokeLinejoin="round"
      strokeLinecap="round"
    >
      <ellipse cx="52" cy="70" rx="42" ry="5" fill="#3986c2" opacity=".09" />
      <path d="M18 41h67l8 20H11Z" fill="#7abaee" stroke="#5da4dd" />
      <g className="prep-paper">
        <rect
          x="38"
          y="9"
          width="38"
          height="44"
          rx="5"
          transform="rotate(13 57 31)"
          fill="#cae6ff"
          stroke="#89bce8"
        />
        <path d="M29 54V10q0-5 5-5h24l12 12v37" fill="#fff" stroke="#5199d4" />
        <path d="M58 5v9q0 3 3 3h9" stroke="#5199d4" fill="#d6efff" />
        <path d="M37 17h12" stroke="#3a91d5" strokeWidth="2.5" />
        <path d="M37 25h25v17H37zm0 8h25m-17-8v17" fill="#ebf8ff" stroke="#9dcaed" />
      </g>
      <path d="M11 53h24l6 6h22l6-6h24v10q0 6-6 6H17q-6 0-6-6Z" fill="#e1f3ff" stroke="#62a9e2" />
      <circle
        cx="78"
        cy="46"
        r="13"
        fill={loaded ? '#16886b' : '#087abf'}
        stroke="#f6fbff"
        strokeWidth="2"
      />
      <path
        d={loaded ? 'm72 46 4 4 8-8' : 'M78 52V40m-5 5 5-5 5 5'}
        stroke="#fff"
        strokeWidth="2"
      />
    </svg>
  );
}
