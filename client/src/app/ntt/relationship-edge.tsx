'use client';

import {BaseEdge, EdgeLabelRenderer, getSmoothStepPath, type EdgeProps} from '@xyflow/react';
import './relationship-edge.css';

export default function RelationshipEdge(props: EdgeProps) {
  const [path, x, y] = getSmoothStepPath(props);
  const text = String(props.data?.relationshipLabel || 'Dependency');
  return <g>
    <title>{text}</title>
    <BaseEdge id={props.id} path={path} markerStart={props.markerStart} markerEnd={props.markerEnd}
      style={props.style} interactionWidth={22}/>
    {props.selected && <EdgeLabelRenderer>
      <div className="ntt-relationship-label" role="status"
        style={{transform:`translate(-50%, -50%) translate(${x}px, ${y}px)`}}>{text}</div>
    </EdgeLabelRenderer>}
  </g>;
}
