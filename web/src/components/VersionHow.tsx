// How a version was made, in words (U-19): shared by the article page's list and a version's page.
import { Link } from "react-router-dom";
import type { VersionRow } from "../api";

export default function VersionHow({ v }: { v: VersionRow }) {
  const when = new Date(v.created_at).toLocaleString();
  if (v.source === "seed") return <>loaded from the help center on {when}</>;
  if (v.source === "proposal") {
    return (
      <>
        proposal from <Link to={`/changes/${v.change_id}#proposal-${v.proposal_id}`}>{v.change_id}</Link> accepted by {v.created_by} on {when}
      </>
    );
  }
  if (v.restored_from !== null) return <>restore of version {v.restored_from} by {v.created_by} on {when}</>;
  return <>edited by hand by {v.created_by} on {when}</>;
}
