import math
import pytest
from backend.app.gazebo_navigation import Grid,velocity


def test_astar_routes_around_obstacle_with_clearance():
    grid=Grid([-3,-3,3,3],[[-.3,-1,.3,1]],radius=.35)
    path=grid.path([-2,0],[2,0])
    assert len(path)>2
    assert all(grid.segment(a,b) for a,b in zip(path,path[1:]))
    assert any(abs(y)>1.3 for x,y in path)


def test_narrow_door_blocks_loaded_robot_but_not_smaller_one():
    walls=[[-.15,-3,.15,-.42],[-.15,.42,.15,3]]
    assert Grid([-3,-3,3,3],walls,radius=.35).path([-2,0],[2,0])
    assert not Grid([-3,-3,3,3],walls,radius=.46).path([-2,0],[2,0])


def test_no_corner_cut_or_path_for_blocked_goal():
    grid=Grid([0,0,3,3],[[1,0,1.5,3]],radius=.2)
    assert not grid.path([.5,.5],[2,.5])
    assert not grid.path([.5,.5],[1.25,1.5])


def test_turn_before_driving_and_stop_at_obstacle():
    grid=Grid([-3,-3,3,3],[[.5,-1,.8,1]],radius=.35)
    v,w=velocity(grid,[0,0,0],[0,2]);assert v==0 and w>0
    v,w=velocity(grid,[0,0,0],[2,0]);assert v==0


def test_map_checks_obstacle_clearance_not_only_center_cell():
    grid=Grid([-2,-2,2,2],[[0,0,.1,.1]],resolution=.05,radius=.35)
    assert not grid.clear([-.25,0])
    assert grid.clear([-.6,0])
def test_triangle_empty_bounding_corner_remains_free():
    from backend.app.gazebo_navigation import Grid
    grid=Grid([0,0,5,5],[[[1,1],[4,1],[1,4]]],resolution=.1,radius=.1)
    assert grid.clear([3.5,3.5])
    assert not grid.clear([1.5,1.5])
    from backend.app.gazebo_navigation import segment_intersects_polygon
    triangle=[[1,1],[4,1],[1,4]]
    assert not segment_intersects_polygon([3,3.5],[4,3.5],triangle)
    assert segment_intersects_polygon([0,1.5],[2,1.5],triangle)


def test_clearance_uses_actual_position_within_a_grid_cell():
    from backend.app.gazebo_navigation import Grid
    grid=Grid([0,0,3,3],[[1.05,1,1.25,2]],resolution=.2,radius=.1)
    assert grid.cell([.89,1.5])==grid.cell([.98,1.5])
    assert grid.clear([.89,1.5])
    assert not grid.clear([.98,1.5])
