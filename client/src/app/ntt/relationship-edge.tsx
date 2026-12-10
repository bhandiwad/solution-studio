'use client';

import {useState} from 'react';
import {BaseEdge, EdgeLabelRenderer, getSmoothStepPath, type EdgeProps} from '@xyflow/react';
import './relationship-edge.css';

export default function RelationshipEdge(props: EdgeProps) {
  const [hovered, setHovered] = useState(false);
  const [path, x, y] = getSmoothStepPath(props);
  const text = String(props.data?.relationshipLabel || 'Dependency');
  const showLabel = Boolean(props.selected || hovered);
  return <g onMouseEnter={() => setHovered(true)} onMouseLeave={() => setHovered(false)}>
    <title>{text}</title>
    <BaseEdge id={props.id} path={path} markerStart={props.markerStart} markerEnd={props.markerEnd}
      style={{...props.style, strokeWidth: showLabel ? 3 : props.style?.strokeWidth}} interactionWidth={24}/>
    {showLabel && <EdgeLabelRenderer>
      <div className="ntt-relationship-label" role="status"
        style={{transform:`translate(-50%, -50%) translate(${x}px, ${y}px)`, zIndex: props.selected ? 20 : 15}}>{text}</div>
    </EdgeLabelRenderer>}
  </g>;
}
