import { highlightParts } from './api.ts';

export function HighlightedText({ text, query }: { text: string; query: string }) {
  const parts = highlightParts(text, query);
  return <>
    {parts.map((part, index) =>
      part.match ? <mark key={index}>{part.text}</mark> : <span key={index}>{part.text}</span>,
    )}
  </>;
}
