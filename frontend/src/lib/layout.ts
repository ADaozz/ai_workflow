import ELK from 'elkjs/lib/elk.bundled.js'
import type { Edge, Node } from '@vue-flow/core'
import type { FlowNodeData } from './flowTransform'

const elk = new ELK()

const NODE_WIDTH = 300
const NODE_HEIGHT = 184

export async function layoutWorkflow(
  nodes: Array<Node<FlowNodeData> & { dimensions?: { width?: number; height?: number } }>,
  edges: Edge[]
): Promise<Node<FlowNodeData>[]> {
  const graph = {
    id: 'root',
    layoutOptions: {
      'elk.algorithm': 'layered',
      'elk.direction': 'RIGHT',
      'elk.spacing.nodeNode': '80',
      'elk.layered.spacing.nodeNodeBetweenLayers': '120',
      'elk.edgeRouting': 'SPLINES'
    },
    children: nodes.map((node) => ({
      id: node.id,
      width: node.dimensions?.width ?? NODE_WIDTH,
      height: node.dimensions?.height ?? NODE_HEIGHT
    })),
    edges: edges.map((edge) => ({
      id: edge.id,
      sources: [edge.source],
      targets: [edge.target]
    }))
  }

  const result = await elk.layout(graph)
  const positions = new Map((result.children ?? []).map((node) => [node.id, { x: node.x ?? 0, y: node.y ?? 0 }]))

  return nodes.map((node) => ({
    ...node,
    position: positions.get(node.id) ?? node.position
  }))
}
