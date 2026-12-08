/** Product videos with VideoObject structured data. Nothing renders (and no schema is added) until a real video is
 *  listed here, so a page never claims a video it doesn't show.
 *
 *  TODO(owner): add YouTube videos as they are published, e.g.
 *    home: { youtubeId: "abc123", title: "AdxLead in 2 minutes", description: "...", uploadDate: "2027-01-10", duration: "PT2M10S" }
 *  Slots in use: home, features, compare, outbound, inbound. */
import { JsonLd } from "./schema";

type Video = { youtubeId: string; title: string; description: string; uploadDate: string; duration: string };
export const VIDEOS: Record<string, Video | undefined> = {};

export function VideoSlot({ slot, className = "" }: { slot: string; className?: string }) {
  const v = VIDEOS[slot];
  if (!v || !/^[\w-]{6,20}$/.test(v.youtubeId)) return null;
  const ld = { "@context": "https://schema.org", "@type": "VideoObject", name: v.title, description: v.description,
    uploadDate: v.uploadDate, duration: v.duration, thumbnailUrl: `https://i.ytimg.com/vi/${v.youtubeId}/hqdefault.jpg`,
    embedUrl: `https://www.youtube-nocookie.com/embed/${v.youtubeId}`, contentUrl: `https://www.youtube.com/watch?v=${v.youtubeId}` };
  return (
    <figure className={className}>
      <JsonLd data={ld} />
      <div className="aspect-video overflow-hidden rounded-lg border border-line bg-white">
        <iframe className="size-full" src={`https://www.youtube-nocookie.com/embed/${v.youtubeId}`} title={v.title} loading="lazy"
          allow="accelerometer; encrypted-media; picture-in-picture" allowFullScreen />
      </div>
      <figcaption className="mt-2 text-[14px] text-muted">{v.title}</figcaption>
    </figure>
  );
}
