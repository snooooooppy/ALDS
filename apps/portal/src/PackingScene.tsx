'use client';

import { memo } from 'react';

// All three cartons share the cooler's projection. They slide behind the front rim.
export const PackingScene = memo(function PackingScene() {
  return (
    <svg
      className="packing-scene"
      viewBox="0 0 600 500"
      fill="none"
      aria-hidden="true"
      focusable="false"
    >
      <defs>
        <linearGradient id="case-front" x2="1" y2="0.8">
          <stop stopColor="#fafdff" />
          <stop offset=".5" stopColor="#eef7ff" />
          <stop offset="1" stopColor="#b5d3f1" />
        </linearGradient>
        <linearGradient id="case-side" x2=".85" y2=".3">
          <stop stopColor="#80a9d5" />
          <stop offset="1" stopColor="#bddbf4" />
        </linearGradient>
        <linearGradient id="case-blue" x2=".2" y2="1">
          <stop stopColor="#29b5f3" />
          <stop offset="1" stopColor="#0072c5" />
        </linearGradient>
        <linearGradient id="case-top" x2=".4" y2="1">
          <stop stopColor="#f9fdff" />
          <stop offset="1" stopColor="#e5f5ff" />
        </linearGradient>
        <linearGradient id="case-inner" x2="0" y2="1">
          <stop stopColor="#2a679d" />
          <stop offset="1" stopColor="#7ab7e4" />
        </linearGradient>
        <filter id="case-shadow" x="-40%" y="-100%" width="180%" height="300%">
          <feGaussianBlur stdDeviation="15" />
        </filter>

        <g id="case-crystal" stroke="currentColor" strokeWidth="3.4" strokeLinecap="round">
          {[0, 60, 120, 180, 240, 300].map((angle) => (
            <path key={angle} transform={`rotate(${angle})`} d="M0 0V-24M-6-18l6 6 6-6" />
          ))}
        </g>
        <path
          id="case-barcode"
          d="M0 0v12m3-12v12m2-12v12m4-12v12m2-12v12m2-12v12m4-12v12m3-12v12m2-12v12m4-12v12m2-12v12m4-12v12m3-12v12m2-12v12"
          stroke="currentColor"
          strokeWidth="1.3"
        />
        <g id="medicine-carton" strokeLinejoin="round">
          <path d="M0 0l106-53 58 23.2-106 53z" fill="url(#case-top)" stroke="#f8fcff" />
          <path d="M58 23.2l106-53v69l-106 53z" fill="url(#case-side)" />
          <path d="M0 0l58 23.2v69L0 69z" fill="url(#case-front)" />
          <path d="M0 0l23-11.5 58 23.2-23 11.5z" fill="currentColor" />
          <path d="M0 0l58 23.2v24L0 24z" fill="currentColor" />
          <path d="M58 23.2l23-11.5v24L58 47.2z" fill="currentColor" />
          <path d="M58 23.2l23-11.5v24L58 47.2z" fill="#003369" opacity=".24" />
          <g transform="matrix(1 .4 0 1 0 0)">
            <path d="M10 12h13m-6.5-6.5v13" stroke="#f8feff" strokeWidth="4" />
            <path d="M10 34H47M10 40H37" stroke="#6a9eca" strokeWidth="2.5" />
            <use href="#case-barcode" x="10" y="49" color="#799ebf" />
            <path d="M0 .5H58" stroke="#f8fdff" opacity=".55" />
          </g>
          <g transform="matrix(1 -.5 1 .4 24 -12)">
            <path d="M10 13h54" stroke="currentColor" strokeWidth="5" />
            <path d="M10 24h39m-39 7h44" stroke="#9dbddd" strokeWidth="2" />
          </g>
          <path d="M58 23.2v69" stroke="#f4fbff" opacity=".65" />
        </g>
      </defs>

      <path
        d="M87 373l170-73 256 72-172 99z"
        fill="#2660a6"
        opacity=".27"
        filter="url(#case-shadow)"
      />
      <path
        d="M106 352l158-79 226 90-157 83z"
        fill="#235387"
        opacity=".33"
        filter="url(#case-shadow)"
      />

      {/* Insulation and the two rear walls inside the open cooler. */}
      <path d="M102 215l159-80 232 93v129l-160 85-231-91z" fill="url(#case-inner)" />
      <path d="M105 218l156-78v137l-156 78z" fill="#85b1d8" />
      <path
        d="M101 215l160-80 232 93-24 12-208-83-136 68z"
        fill="url(#case-top)"
        stroke="#f6fcff"
        strokeWidth="2"
      />
      <path d="M125 225l136-68 207 83" stroke="#3c82bb" strokeWidth="3" />
      <path d="M127 235l133-66 202 81" stroke="#65d6fd" strokeWidth="9" />

      <g className="carton carton-left">
        <use href="#medicine-carton" x="149" y="215" color="#1687d5" />
      </g>
      <g className="carton carton-middle">
        <use href="#medicine-carton" x="214" y="241" color="#32b3e7" />
      </g>
      <g className="carton carton-right">
        <use href="#medicine-carton" x="279" y="267" color="#1175ca" />
      </g>

      {/* The two visible sides mask the load as it settles into the box. */}
      <path d="M101 215l232 93v142l-224-90q-8-3-8-12z" fill="url(#case-front)" />
      <path d="M333 308l160-80v131q0 10-9 15l-151 76z" fill="url(#case-side)" />
      <path d="M101 215l24 10 208 83-24-10z" fill="#f6fcff" />
      <path
        d="M101 215l23-11 208 83 138-69 23 10-160 80z"
        fill="url(#case-top)"
        stroke="#f6fcff"
        strokeWidth="2"
        strokeLinejoin="round"
      />
      <path d="M124 204l208 83 138-69" stroke="#b7d8f4" strokeWidth="2" />
      <path d="M101 216l232 93v15l-232-93z" fill="url(#case-blue)" />
      <path d="M333 309l160-80v15l-160 80z" fill="#0768b7" />
      <path d="M101 337l232 93v20l-224-90q-8-3-8-12z" fill="url(#case-blue)" />
      <path d="M333 430l160-80v9q0 10-9 15l-151 76z" fill="#0660ad" />
      <path d="M332 324v106" stroke="#e9f7ff" strokeWidth="3" />
      <g transform="matrix(1 .4 0 1 101 215)">
        <use href="#case-crystal" x="57" y="72" color="#0780c9" />
        <text
          x="93"
          y="83"
          fontFamily="Avenir Next, system-ui, sans-serif"
          fontWeight="800"
          fontSize="33"
          letterSpacing="1"
          fill="#135ba0"
        >
          ALDS
        </text>
        {[16, 194].map((offset) => (
          <g key={offset} transform={`translate(${offset} 12)`}>
            <rect width="22" height="25" rx="4" fill="#92b2d2" />
            <rect width="22" height="22" rx="3" fill="url(#case-front)" stroke="#c0d7ef" />
            <rect x="4" y="6" width="14" height="5" rx="2.5" fill="#779abf" />
          </g>
        ))}
      </g>
      <g transform="matrix(1 -.5 0 1 333 308)">
        <rect x="39" y="35" width="82" height="27" rx="9" fill="#c7e5ff" />
        <rect x="39" y="33" width="82" height="26" rx="8" fill="#799fc7" />
        <rect x="44" y="36" width="72" height="19" rx="6" fill="#4979a8" />
        <rect x="44" y="36" width="72" height="9" rx="3" fill="#d2e8f9" />
        <rect x="86" y="75" width="51" height="30" rx="2" fill="#e4f3ff" />
        <use href="#case-barcode" x="93" y="81" color="#507ca8" />
        <path d="M94 98h18m5 0h12" stroke="#759ebb" strokeWidth="2" />
      </g>

      <g className="cooler-lid">
        <path
          d="M96 190l237 95 165-83v27l-165 83-237-95z"
          fill="url(#case-front)"
          stroke="#d4e8fa"
          strokeLinejoin="round"
        />
        <path d="M333 285l165-83v27l-165 83z" fill="url(#case-side)" />
        <path
          d="M96 190l165-83 237 95-165 83z"
          fill="url(#case-top)"
          stroke="#f9feff"
          strokeWidth="3"
          strokeLinejoin="round"
        />
        <path
          d="M126 190l135-68 207 80-135 68z"
          fill="#dcefff"
          stroke="#bedbf4"
          strokeWidth="2"
          strokeLinejoin="round"
        />
        <use href="#case-crystal" transform="matrix(1.5 .6 -1.3 .65 297 196)" color="#69acda" />
      </g>
    </svg>
  );
});
