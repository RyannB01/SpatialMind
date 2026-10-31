import json
import numpy as np
import pytest
import trimesh
from backend.app.gazebo_mission import enlarge,obstacles,robot_model


def test_resize_preserves_furniture_and_supported_objects(tmp_path):
    from backend.app.room_proxy import build_room_proxy,DEFAULT_DIMENSIONS
    source=tmp_path/'source';source.mkdir()
    build_room_proxy(source,'fixture',dict(DEFAULT_DIMENSIONS),lambda *_:None)
    before=trimesh.load(source/'model.glb',force='scene',process=False)
    original=(source/'model.glb').read_bytes()
    meshes,layout=enlarge(source,tmp_path/'enlarged',2)
    assert layout['dimensions']['width_m']==DEFAULT_DIMENSIONS['width_m']*2
    assert layout['dimensions']['height_m']==DEFAULT_DIMENSIONS['height_m']
    for name in ['bed.mattress','chair.seat','desk.cover']:
        t,g=before.graph[name];m=before.geometry[g].copy();m.apply_transform(t)
        np.testing.assert_allclose(meshes[name].extents,m.extents)
    for name in ['wall.left.right','wall.right.panel']:
        t,g=before.graph[name];m=before.geometry[g].copy();m.apply_transform(t)
        assert meshes[name].extents[0]==pytest.approx(m.extents[0])
    for child,parent in layout['resizing']['supported_objects'].items():
        assert child!=parent
    assert (source/'model.glb').read_bytes()==original
    assert 'pillow' in layout['resizing']['supported_objects']
    from backend.app.fire_materials import object_material_assignments
    assignments=lambda p:{part['part']:part['material'] for item in object_material_assignments(p)['objects'] for part in item['parts']}
    assert assignments(source)==assignments(tmp_path/'enlarged')


def test_robot_joint_axes_and_no_startup_package_connection():
    robot=robot_model([0,0])
    for joint in robot.findall('joint[@type="revolute"]'):
        assert joint.find('axis/xyz').text=='0 0 1'
    assert robot.find('plugin[@name="gz::sim::systems::DetachableJoint"]') is None
    from backend.app.gazebo_mission import pickup_plugin
    coupling=pickup_plugin()
    assert coupling.find('initial_attach').text=='true'
    assert coupling.find('detach_topic').text=='/rescue/detach'
    assert coupling.find('parent_link').text=='pickup_carriage'
    lift=robot.find('joint[@name="lift_joint"]')
    assert lift.get('type')=='prismatic'
    assert float(lift.find('axis/limit/upper').text)==.45
    reach=robot.find('joint[@name="reach_joint"]')
    assert reach.find('axis/xyz').text=='1 0 0'
    assert float(reach.find('axis/limit/lower').text)==-.34


def test_vertical_obstacle_activity_checks_full_robot_height():
    low=trimesh.creation.box([.2,.2,.1]);low.apply_translation([0,0,.05])
    high=trimesh.creation.box([.2,.2,.1]);high.apply_translation([0,0,1])
    assert len(obstacles({'low':low,'high':high}))==1
    overhead=trimesh.creation.box([.2,.2,.1]);overhead.apply_translation([0,0,.5])
    assert not obstacles({'overhead':overhead})
    assert len(obstacles({'overhead':overhead},height=.6))==1
    # A fallen thin panel can jam wheel/support contacts despite being below
    # the previous 2.5 cm cutoff. Only floor/contact noise below 2 mm is ignored.
    rubble=trimesh.creation.box([1,.5,.02]);rubble.apply_translation([0,0,.01])
    assert len(obstacles({'thin_rubble':rubble}))==1


def test_mission_requires_a_real_wall_debris_detour():
    from backend.app.gazebo_mission import choose_mission
    from backend.app.gazebo_navigation import Grid
    import pytest
    bounds=[0,0,6,6];debris=[[2.4,1.7,3.6,2.3]]
    base,goal,normal,rescue=choose_mission(bounds,[],debris,debris)
    walls=Grid(bounds,debris)
    assert any(not walls.segment(a,b) for a,b in zip(normal,normal[1:]))
    assert all(walls.segment(a,b) for a,b in zip(rescue,rescue[1:]))
    assert Grid(bounds,debris,radius=.35).path(base,goal)
    with pytest.raises(ValueError,match='no demonstrated wall-debris detour'):
        choose_mission(bounds,[],[],[])


def test_general_room_does_not_invent_wall_failure():
    from backend.app.gazebo_mission import choose_mission
    from backend.app.gazebo_navigation import Grid
    bounds=[-3,-3,3,3];obstruction=[[-.5,-.5,.5,.5]]
    base,goal,normal,rescue=choose_mission(bounds,obstruction,obstruction,[],require_wall_detour=False)
    assert normal==rescue
    assert all(Grid(bounds,obstruction,radius=.4).segment(a,b) for a,b in zip(rescue,rescue[1:]))
    assert np.linalg.norm(np.array(base)-goal)>1.2


def test_general_mission_prefers_a_real_reachable_wall_detour():
    from backend.app.gazebo_mission import choose_mission
    from backend.app.gazebo_navigation import Grid,segment_intersects_polygon
    debris=[[2.4,1.7,3.6,2.3]];original=[list(p) for p in debris]
    base,goal,normal,rescue=choose_mission([0,0,6,6],[],debris,debris,
        require_wall_detour=False,prefer_wall_detour=True)
    assert any(segment_intersects_polygon(a,b,debris[0]) for a,b in zip(normal,normal[1:]))
    grid=Grid([0,0,6,6],debris,radius=.4)
    assert all(grid.segment(a,b) for a,b in zip(rescue,rescue[1:]))
    assert debris==original and normal!=rescue


def test_unscaled_conversion_keeps_every_part_and_label(tmp_path):
    from backend.app.room_proxy import build_room_proxy,DEFAULT_DIMENSIONS
    from backend.app.fire_materials import object_material_assignments
    source=tmp_path/'source';source.mkdir()
    build_room_proxy(source,'fixture',dict(DEFAULT_DIMENSIONS),lambda *_:None)
    original=trimesh.load(source/'model.glb',force='scene',process=False)
    before={p.relative_to(source):p.read_bytes() for p in source.rglob('*') if p.is_file()}
    meshes,layout=enlarge(source,tmp_path/'copy',1)
    assert set(meshes)==set(original.graph.nodes_geometry)
    for node in meshes:
        transform,key=original.graph[node];mesh=original.geometry[key].copy();mesh.apply_transform(transform)
        np.testing.assert_allclose(meshes[node].vertices,mesh.vertices,atol=1e-7)
        np.testing.assert_array_equal(meshes[node].faces,mesh.faces)
    assignments=lambda folder:[(o['key'],[(p['part'],p['material']) for p in o['parts']]) for o in object_material_assignments(folder)['objects']]
    assert assignments(source)==assignments(tmp_path/'copy')
    assert before=={p.relative_to(source):p.read_bytes() for p in source.rglob('*') if p.is_file()}


def test_fire_deformation_is_exported_in_collision_geometry():
    from backend.app.gazebo_mission import aftermath_meshes
    mesh=trimesh.creation.box([1,2,1]);mesh.apply_translation([0,1,0])
    preview={'objects':[{'key':'plastic','parts':['seat'],'center':[0,1,0],'size':[1,2,1]}],
             'frames':[{'objects':[{'key':'plastic','position':[0,1,0],'rotation':[0,0,0,1],'deformation_y':.4}]}]}
    after=aftermath_meshes({'seat':mesh},preview)['plastic__seat']
    assert after.extents[2]==pytest.approx(.8)
    assert after.bounds[0,2]==pytest.approx(0)


def test_floating_aftermath_settles_with_contacts(tmp_path):
    from backend.app.gazebo_aftermath import settle_aftermath
    floor=trimesh.creation.box([4,4,.1]);floor.apply_translation([0,0,-.05])
    box=trimesh.creation.box([.3,.3,.3]);box.apply_translation([0,0,1.5])
    preview={'objects':[{'key':'bottle','mass_kg':.2,'friction':.4}],
             'frames':[{'objects':[{'key':'bottle','effective_mass_kg':.3}]}]}
    result,state=settle_aftermath({'floor':floor,'bottle__plastic':box},preview,tmp_path,3)
    assert -.01<result['bottle__plastic'].bounds[0,2]<.02
    assert state['max_speed_m_s']<.15 and state['water_present'] is False
    np.testing.assert_allclose(result['floor'].vertices,floor.vertices)


def test_export_zip_paths_are_checked_before_extraction(tmp_path):
    import zipfile
    from backend.app.gazebo_aftermath import mission_source
    archive=tmp_path/'bad.zip'
    with zipfile.ZipFile(archive,'w') as z:
        z.writestr('first.txt','must not be written')
        z.writestr('../escape.txt','bad')
    with pytest.raises(ValueError,match='Unsafe path'):mission_source(archive,tmp_path/'mission')
    assert not (tmp_path/'mission/imported-source/first.txt').exists()
    (tmp_path/'asset.glb').write_bytes(b'glTF')
    with pytest.raises(ValueError,match='full SpatialMind'):mission_source(tmp_path/'asset.glb',tmp_path/'mission')
