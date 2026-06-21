import type { Edge, Node } from '@vue-flow/core'
import { MarkerType } from '@vue-flow/core'
import type { WorkflowDsl, WorkflowEdge, WorkflowNode } from './workflowSchema'

export type FlowNodeData = WorkflowNode & {
  selected?: boolean
}

export function dslToFlow(dsl: WorkflowDsl): { nodes: Node<FlowNodeData>[]; edges: Edge[] } {
  return {
    nodes: dsl.nodes.map((node, index) => workflowNodeToFlowNode(node, index)),
    edges: dsl.edges.map((edge, index) => workflowEdgeToFlowEdge(edge, index))
  }
}

export function workflowNodeToFlowNode(node: WorkflowNode, index: number): Node<FlowNodeData> {
  return {
    id: node.id,
    type: 'workflow',
    position: { x: 180 + index * 360, y: 220 + (index % 2) * 120 },
    data: node,
    draggable: true
  }
}

export function workflowEdgeToFlowEdge(edge: WorkflowEdge, index = 0): Edge {
  return {
    id: edge.id ?? `${edge.source}-${edge.sourceHandle ?? 'out'}-${edge.target}-${edge.targetHandle ?? 'in'}-${index}`,
    source: edge.source,
    target: edge.target,
    sourceHandle: edge.sourceHandle,
    targetHandle: edge.targetHandle,
    label: edge.label,
    type: 'default',
    animated: true,
    markerEnd: MarkerType.ArrowClosed,
    style: { stroke: '#6b5f80', strokeWidth: 2 }
  }
}

export function flowToDsl(
  base: WorkflowDsl,
  nodes: Node<FlowNodeData>[],
  edges: Edge[]
): WorkflowDsl {
  const nodeById = new Map(base.nodes.map((node) => [node.id, node]))
  return {
    ...base,
    nodes: nodes.map((node) => {
      const data = node.data as WorkflowNode
      return { ...(nodeById.get(node.id) ?? data), ...data }
    }),
    edges: edges.map(
      (edge): WorkflowEdge => ({
        id: edge.id,
        source: edge.source,
        target: edge.target,
        sourceHandle: edge.sourceHandle ?? undefined,
        targetHandle: edge.targetHandle ?? undefined,
        label: typeof edge.label === 'string' ? edge.label : undefined
      })
    )
  }
}
